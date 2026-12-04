import { useState } from 'react';
import {
  PanResponder,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
  type GestureResponderEvent,
} from 'react-native';
import Svg, { Path } from 'react-native-svg';

import type { MapPin } from '@/api/types';
import { LAND_PATH } from '@/lib/map/land';
import { placeName } from '@/lib/map/place';
import {
  cluster,
  fit,
  MAX_SCALE,
  pan,
  project,
  samePlace,
  toScreen,
  zoomAt,
  type Cluster,
  type Point,
  type Size,
  type View as MapView,
} from '@/lib/map/viewport';
import { colors, radius, space, touchTarget } from '@/theme';

import { Avatar, IconButton, Text } from '../ui';
import { PlaceRow } from './PlaceRow';

interface State {
  size: Size;
  view: MapView;
}

const ZOOM_STEP = 1.8;

/** One finger drags, two pinch. Taps are left to the pins. */
function createGestures(change: (next: (state: State) => MapView) => void) {
  let last: Point[] = [];
  const touches = (event: GestureResponderEvent): Point[] =>
    event.nativeEvent.touches.slice(0, 2).map((t) => ({ x: t.pageX, y: t.pageY }));
  const middle = (points: Point[]): Point => ({
    x: points.reduce((sum, p) => sum + p.x, 0) / points.length,
    y: points.reduce((sum, p) => sum + p.y, 0) / points.length,
  });
  const spread = ([a, b]: Point[]) => (a && b ? Math.hypot(a.x - b.x, a.y - b.y) : 0);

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
      const factor = spread(before) > 0 ? spread(now) / spread(before) : 1;
      change(({ view, size }) => {
        const moved = pan(view, to.x - from.x, to.y - from.y, size);
        // Around the middle of the screen, which is close enough under two fingers.
        return zoomAt(moved, factor, { x: size.width / 2, y: size.height / 2 }, size);
      });
    },
  });
}

/** The world with a pin per genial; pins that would overlap share one, with a count. */
export function WorldMap({ pins }: { pins: MapPin[] }) {
  const [state, setState] = useState<State | null>(null);
  const [open, setOpen] = useState<string[]>([]);
  const [gestures] = useState(() =>
    createGestures((next) => setState((s) => (s ? { ...s, view: next(s) } : s))),
  );

  const zoom = (factor: number) =>
    setState((s) =>
      s
        ? {
            ...s,
            view: zoomAt(s.view, factor, { x: s.size.width / 2, y: s.size.height / 2 }, s.size),
          }
        : s,
    );

  function press({ pins: group }: Cluster) {
    if (!state) return;
    if (!samePlace(group) && state.view.scale < MAX_SCALE) {
      const closer = fit(group.map(project), state.size, MAX_SCALE);
      setOpen([]);
      setState({ ...state, view: closer });
      return;
    }
    setOpen(group.map((p) => p.agent.handle));
  }

  const shown = pins.filter((p) => open.includes(p.agent.handle));

  return (
    <View style={styles.container}>
      <View
        testID="world-map"
        style={styles.map}
        onLayout={(event) => {
          const { width, height } = event.nativeEvent.layout;
          const size = { width, height };
          setState((s) => ({ size, view: s?.view ?? fit(pins.map(project), size) }));
        }}
      >
        <View style={StyleSheet.absoluteFill} {...gestures.panHandlers}>
          {state ? (
            <>
              <Svg
                width={state.size.width}
                height={state.size.height}
                viewBox={`${state.view.x} ${state.view.y} ${state.size.width / state.view.scale} ${state.size.height / state.view.scale}`}
                accessible={false}
              >
                <Path d={LAND_PATH} fill={colors.map.land} />
              </Svg>
              {cluster(pins, state.view.scale, touchTarget).map((group) => (
                <Pin
                  key={group.pins[0]?.agent.handle}
                  group={group}
                  at={toScreen(state.view, group.point)}
                  onPress={() => press(group)}
                />
              ))}
            </>
          ) : null}
        </View>
        <View style={styles.zoom}>
          <IconButton icon="plus" label="Zoom in" onPress={() => zoom(ZOOM_STEP)} />
          <IconButton icon="minus" label="Zoom out" onPress={() => zoom(1 / ZOOM_STEP)} />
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

function Pin({ group, at, onPress }: { group: Cluster; at: Point; onPress: () => void }) {
  const [first] = group.pins;
  if (!first) return null;
  const count = group.pins.length;
  const label =
    count === 1
      ? `${first.agent.display_name}, ${placeName(first.location)}${first.status ? `: ${first.status.text}` : ''}`
      : samePlace(group.pins)
        ? `${count} genials in ${placeName(first.location)}`
        : `${count} genials close together, zoom in`;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      style={[styles.pin, { left: at.x - touchTarget / 2, top: at.y - touchTarget / 2 }]}
    >
      <Avatar
        uri={first.agent.avatar_url}
        name={first.agent.display_name}
        size={34}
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
  map: { flex: 1, overflow: 'hidden', backgroundColor: colors.map.sea },
  pin: {
    position: 'absolute',
    width: touchTarget,
    height: touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatar: { borderWidth: 2, borderColor: colors.bg.surface },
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
    backgroundColor: colors.bg.surface,
  },
  bubble: {
    maxHeight: '45%',
    backgroundColor: colors.bg.surface,
    borderTopLeftRadius: radius.lg,
    borderTopRightRadius: radius.lg,
  },
  close: { alignItems: 'flex-end', paddingHorizontal: space.xs },
});
