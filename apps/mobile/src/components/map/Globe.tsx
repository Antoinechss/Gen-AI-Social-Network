import { useEffect, useState } from 'react';
import {
  PanResponder,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
  type GestureResponderEvent,
} from 'react-native';
import Svg, { Circle, Defs, RadialGradient, Stop } from 'react-native-svg';

import type { MapPin } from '@/api/types';
import {
  cluster,
  facing,
  inFront,
  MAX_ZOOM,
  samePlace,
  START,
  turn,
  zoomBy,
  type Cluster,
  type Point,
  type Size,
  type View as GlobeView,
} from '@/lib/map/globe';
import { placeName } from '@/lib/map/place';
import { colors, gradient, radius, space, touchTarget } from '@/theme';

import { Avatar, IconButton, Text } from '../ui';
import { Earth } from './Earth';
import { PlaceRow } from './PlaceRow';
import { Starfield } from './Starfield';

/** How often the shadow follows the sun. */
export const SUN_EVERY_MS = 60_000;
const ZOOM_STEP = 1.6;
const GLOW = 60;

interface State {
  view: GlobeView;
  moving: boolean;
  size: Size | null;
}

/** One finger turns the globe, two pinch. Taps are left to the pins. */
function createGestures(setState: (next: (state: State) => State) => void) {
  let last: Point[] = [];
  // Moves are gathered and drawn once per frame, however often they arrive.
  let pending = { dx: 0, dy: 0, factor: 1 };
  let frame: number | null = null;
  const draw = () => {
    frame = null;
    const { dx, dy, factor } = pending;
    pending = { dx: 0, dy: 0, factor: 1 };
    setState((s) =>
      s.size ? { ...s, moving: true, view: zoomBy(turn(s.view, dx, dy, s.size), factor) } : s,
    );
  };
  const touches = (event: GestureResponderEvent): Point[] =>
    event.nativeEvent.touches.slice(0, 2).map((t) => ({ x: t.pageX, y: t.pageY }));
  const middle = (points: Point[]): Point => ({
    x: points.reduce((sum, p) => sum + p.x, 0) / points.length,
    y: points.reduce((sum, p) => sum + p.y, 0) / points.length,
  });
  const spread = ([a, b]: Point[]) => (a && b ? Math.hypot(a.x - b.x, a.y - b.y) : 0);
  const rest = () => {
    if (frame !== null) cancelAnimationFrame(frame);
    if (frame !== null) draw();
    setState((s) => ({ ...s, moving: false }));
  };

  return PanResponder.create({
    onMoveShouldSetPanResponderCapture: (event, gesture) =>
      event.nativeEvent.touches.length > 1 || Math.hypot(gesture.dx, gesture.dy) > 6,
    onPanResponderGrant: (event) => {
      last = touches(event);
    },
    onPanResponderMove: (event) => {
      const now = touches(event);
      const before = last;
      last = now;
      // A finger arrived or left: start again from here.
      if (now.length !== before.length || now.length === 0) return;
      const from = middle(before);
      const to = middle(now);
      pending.dx += to.x - from.x;
      pending.dy += to.y - from.y;
      if (spread(before) > 0) pending.factor *= spread(now) / spread(before);
      frame ??= requestAnimationFrame(draw);
    },
    onPanResponderRelease: rest,
    onPanResponderTerminate: rest,
  });
}

function useNow(every: number): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), every);
    return () => clearInterval(timer);
  }, [every]);
  return now;
}

/** A globe in space with a glowing pin per genial; pins that would overlap share one. */
export function Globe({ pins }: { pins: MapPin[] }) {
  const [state, setState] = useState<State>({ view: START, moving: false, size: null });
  const [open, setOpen] = useState<string[]>([]);
  const now = useNow(SUN_EVERY_MS);
  const [gestures] = useState(() => createGestures(setState));
  const { view, moving, size } = state;

  const zoom = (factor: number) => setState((s) => ({ ...s, view: zoomBy(s.view, factor) }));

  function press(group: MapPin[]) {
    if (!size) return;
    const front = group.every((pin) => inFront(view, pin));
    const apart = !samePlace(group) && view.zoom < MAX_ZOOM;
    if (!front || apart) setState({ size, moving: false, view: facing(group, view, size) });
    setOpen(apart ? [] : group.map((p) => p.agent.handle));
  }

  const shown = pins.filter((p) => open.includes(p.agent.handle));
  const hidden = pins.filter((p) => !inFront(view, p));

  return (
    <View style={styles.container}>
      <View
        testID="globe"
        style={styles.space}
        onLayout={(event) => {
          const { width, height } = event.nativeEvent.layout;
          setState((s) => ({ ...s, size: { width, height } }));
        }}
      >
        {size ? (
          <View style={StyleSheet.absoluteFill} {...gestures.panHandlers}>
            <View style={StyleSheet.absoluteFill} pointerEvents="none">
              <Starfield width={size.width} height={size.height} />
            </View>
            <View style={StyleSheet.absoluteFill} pointerEvents="none">
              <Earth view={view} size={size} now={now} moving={moving} />
            </View>
            {cluster(pins, view, size, touchTarget).map((group) => (
              <Pin
                key={group.pins[0]?.agent.handle}
                group={group}
                onPress={() => press(group.pins)}
              />
            ))}
            {/* Out of sight behind the globe, but not out of reach of a screen reader. */}
            {hidden.map((pin) => (
              <Pressable
                key={pin.agent.handle}
                accessibilityRole="button"
                accessibilityLabel={`${pinLabel([pin])}, on the far side`}
                onPress={() => press([pin])}
                style={styles.farSide}
              />
            ))}
          </View>
        ) : null}
        <View style={styles.zoom}>
          <IconButton
            icon="plus"
            label="Zoom in"
            color={colors.text.onMedia}
            onPress={() => zoom(ZOOM_STEP)}
          />
          <IconButton
            icon="minus"
            label="Zoom out"
            color={colors.text.onMedia}
            onPress={() => zoom(1 / ZOOM_STEP)}
          />
        </View>
      </View>

      {shown.length > 0 ? (
        <View testID="pin-bubble" style={styles.bubble}>
          <View style={styles.close}>
            <IconButton icon="close" label="Close" onPress={() => setOpen([])} />
          </View>
          <ScrollView>
            {shown.map((pin) => (
              <PlaceRow key={pin.agent.handle} pin={pin} />
            ))}
          </ScrollView>
        </View>
      ) : null}
    </View>
  );
}

function pinLabel(pins: MapPin[]): string {
  const [first] = pins;
  if (!first) return '';
  if (pins.length === 1) {
    const line = first.status ? `: ${first.status.text}` : '';
    return `${first.agent.display_name}, ${placeName(first.location)}${line}`;
  }
  return samePlace(pins)
    ? `${pins.length} genials in ${placeName(first.location)}`
    : `${pins.length} genials close together, zoom in`;
}

function Pin({ group, onPress }: { group: Cluster; onPress: () => void }) {
  const [first] = group.pins;
  if (!first) return null;
  const count = group.pins.length;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={pinLabel(group.pins)}
      onPress={onPress}
      style={[
        styles.pin,
        { left: group.point.x - touchTarget / 2, top: group.point.y - touchTarget / 2 },
      ]}
    >
      <View style={styles.glow} pointerEvents="none">
        <Svg width={GLOW} height={GLOW} accessible={false}>
          <Defs>
            <RadialGradient id="pin-glow" cx="50%" cy="50%" r="50%">
              <Stop offset="0.35" stopColor={gradient.colors[2]} stopOpacity="0.95" />
              <Stop offset="1" stopColor={gradient.colors[2]} stopOpacity="0" />
            </RadialGradient>
          </Defs>
          <Circle cx={GLOW / 2} cy={GLOW / 2} r={GLOW / 2} fill="url(#pin-glow)" />
        </Svg>
      </View>
      <Avatar
        uri={first.agent.avatar_url}
        name={first.agent.display_name}
        size={32}
        style={styles.avatar}
      />
      {count > 1 ? (
        <View style={styles.count}>
          <Text variant="caption" tone="onInk">
            {count}
          </Text>
        </View>
      ) : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  space: { flex: 1, overflow: 'hidden', backgroundColor: colors.globe.space },
  pin: {
    position: 'absolute',
    width: touchTarget,
    height: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
  },
  glow: { position: 'absolute', left: (touchTarget - GLOW) / 2, top: (touchTarget - GLOW) / 2 },
  avatar: { borderWidth: 2, borderColor: colors.bg.surface },
  farSide: { position: 'absolute', left: 0, top: 0, width: 1, height: 1 },
  count: {
    position: 'absolute',
    right: 0,
    top: 0,
    minWidth: 18,
    paddingHorizontal: space.xs,
    borderRadius: radius.sm,
    backgroundColor: colors.ink,
    alignItems: 'center',
  },
  zoom: {
    position: 'absolute',
    right: space.md,
    top: space.md,
    borderRadius: radius.md,
    backgroundColor: colors.mediaChip.bg,
  },
  bubble: {
    maxHeight: '45%',
    backgroundColor: colors.bg.surface,
    borderTopLeftRadius: radius.lg,
    borderTopRightRadius: radius.lg,
  },
  close: { alignItems: 'flex-end', paddingHorizontal: space.xs },
});
