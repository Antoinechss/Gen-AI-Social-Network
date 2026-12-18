import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import {
  GestureDetector,
  usePanGesture,
  usePinchGesture,
  useSimultaneousGestures,
} from 'react-native-gesture-handler';
import Animated, {
  cancelAnimation,
  Easing,
  useAnimatedProps,
  useSharedValue,
  withDelay,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';
import Svg, { Circle, Defs, RadialGradient, Stop } from 'react-native-svg';

import type { MapPin } from '@/api/types';
import {
  cluster,
  facing,
  inFront,
  MAX_ZOOM,
  move,
  samePlace,
  sortPins,
  START,
  turn,
  zoomBy,
  type Cluster,
  type Size,
  type View as GlobeView,
} from '@/lib/map/globe';
import { Motion } from '@/lib/map/motion';
import { placeName } from '@/lib/map/place';
import { colors, gradient, radius, space, touchTarget } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { Avatar, IconButton, Text } from '../ui';
import { Earth, type Tier } from './Earth';
import { PinPanel } from './PinPanel';
import { Starfield } from './Starfield';

/** How often the shadow follows the sun. */
export const SUN_EVERY_MS = 60_000;
const ZOOM_STEP = 1.6;
const GLOW = 60;
/** From this zoom on, a pin shows the genial's face instead of a glowing dot. */
export const AVATAR_ZOOM = 1.8;
const PULSE_MS = 2400;

interface State {
  view: GlobeView;
  tier: Tier;
  size: Size | null;
}

/**
 * What the fingers do to the globe: one turns it (and flings it), two pinch. The recognising is
 * gesture-handler's, in native code, so a turn doesn't wait on the JS thread to be seen and
 * doesn't fight the screen's own gestures (the back swipe); the drawing is still React's, once
 * per frame, so these callbacks run on the JS thread. Taps are left to the pins.
 */
export function createInput(setState: (next: (state: State) => State) => void, motion: Motion) {
  // Moves are gathered and drawn once per frame, however often they arrive.
  let pending = { dx: 0, dy: 0, factor: 1 };
  let frame: number | null = null;
  // How many of the two gestures (turn, pinch) are going, and whether two fingers were down.
  let going = 0;
  let pinched = false;
  const draw = () => {
    frame = null;
    const { dx, dy, factor } = pending;
    pending = { dx: 0, dy: 0, factor: 1 };
    setState((s) =>
      s.size ? { ...s, tier: 'drag', view: zoomBy(turn(s.view, dx, dy, s.size), factor) } : s,
    );
  };
  const schedule = () => {
    frame ??= requestAnimationFrame(draw);
  };

  return {
    /** A turn or a pinch took hold: the globe stops whatever it was doing. */
    begin() {
      if (going++ > 0) return;
      pinched = false;
      motion.grab();
      setState((s) => ({ ...s, tier: 'drag' }));
    },
    /** The fingers moved: by this much on screen (the middle of two, if two). */
    turn(dx: number, dy: number, fingers: number) {
      if (fingers > 1) pinched = true;
      pending.dx += dx;
      pending.dy += dy;
      schedule();
    },
    /** The spread of two fingers changed by this factor. */
    zoom(factor: number) {
      pinched = true;
      pending.factor *= factor;
      schedule();
    },
    /**
     * A gesture ended. The last finger lifting carries what it still has (points per second) as a
     * fling, unless it was a pinch or the gesture was cancelled.
     */
    end(vx: number, vy: number, flingable: boolean) {
      if (frame !== null) {
        cancelAnimationFrame(frame);
        draw();
      }
      going = Math.max(0, going - 1);
      if (going > 0) return;
      const fling = flingable && !pinched;
      motion.release(fling ? vx / 1000 : 0, fling ? vy / 1000 : 0);
    },
  };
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
  const sortedPins = useMemo(() => sortPins(pins), [pins]);
  const [state, setState] = useState<State>({ view: START, tier: 'rest', size: null });
  const [open, setOpen] = useState<string[]>([]);
  const now = useNow(SUN_EVERY_MS);
  const reduceMotion = usePrefersReducedMotion();
  const [motion] = useState(() => new Motion());
  const [input] = useState(() => createInput(setState, motion));
  const pan = usePanGesture({
    testID: 'globe:pan',
    runOnJS: true,
    minDistance: 6,
    maxPointers: 2,
    onActivate: () => input.begin(),
    onUpdate: (event) => input.turn(event.changeX, event.changeY, event.numberOfPointers),
    onDeactivate: (event) => input.end(event.velocityX, event.velocityY, !event.canceled),
  });
  const pinch = usePinchGesture({
    testID: 'globe:pinch',
    runOnJS: true,
    onActivate: () => input.begin(),
    onUpdate: (event) => input.zoom(event.scaleChange),
    onDeactivate: () => input.end(0, 0, false),
  });
  const gestures = useSimultaneousGestures(pan, pinch);
  const { view, tier, size } = state;

  // What the animation loop reads: kept up to date after each drawing.
  const latest = useRef({ view, turning: false, tier });
  const turning = !reduceMotion && open.length === 0;
  useEffect(() => {
    latest.current = { view, turning, tier };
  });

  useEffect(() => {
    if (!size) return;
    let frame = requestAnimationFrame(tick);
    let before = performance.now();
    function tick() {
      frame = requestAnimationFrame(tick);
      const at = performance.now();
      const dt = Math.min(at - before, 64);
      before = at;
      const { turning, tier } = latest.current;
      // Nothing can happen: don't even ask.
      if (!motion.busy && !turning && tier === 'rest') return;
      const step = motion.step(dt, at, turning);
      if (step.kind === 'held') return;
      if (step.kind === 'idle') {
        if (tier !== 'rest') setState((s) => ({ ...s, tier: 'rest' }));
        return;
      }
      const next: Tier = step.kind === 'turn' ? 'glide' : 'drag';
      const moves =
        step.at || step.dx || step.dy || step.longitude || step.latitude || step.zoom !== 1;
      if (moves || step.arrived) {
        setState((s) => (s.size ? { ...s, tier: next, view: move(s.view, step, s.size) } : s));
      }
      step.arrived?.();
    }
    return () => cancelAnimationFrame(frame);
  }, [size, motion]);

  const zoom = (factor: number) => {
    motion.poke();
    setState((s) => ({ ...s, view: zoomBy(s.view, factor) }));
  };

  function press(group: MapPin[]) {
    if (!size) return;
    const apart = !samePlace(group) && view.zoom < MAX_ZOOM;
    const target = facing(group, view, size);
    const arrive = () => {
      setOpen(apart ? [] : group.map((p) => p.agent.handle));
      motion.poke();
    };
    setOpen([]);
    if (reduceMotion) {
      setState({ size, tier: 'rest', view: target });
      arrive();
    } else {
      // Turn to the pin first, then show who it is.
      motion.flyTo(view, target, arrive);
    }
  }

  const close = useCallback(() => {
    motion.poke();
    setOpen([]);
  }, [motion]);

  // The latest `press`, behind a function that doesn't change, so memoized pins aren't redrawn.
  const pressRef = useRef(press);
  useEffect(() => {
    pressRef.current = press;
  });
  const pressStable = useCallback((group: MapPin[]) => pressRef.current(group), []);

  // Not a new array on every frame: the panel is only redrawn when who it shows changes.
  const shown = useMemo(() => pins.filter((p) => open.includes(p.agent.handle)), [pins, open]);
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
          <GestureDetector gesture={gestures}>
            <View style={StyleSheet.absoluteFill} collapsable={false}>
              <View style={StyleSheet.absoluteFill} pointerEvents="none">
                <Starfield width={size.width} height={size.height} view={view} />
              </View>
              <View style={StyleSheet.absoluteFill} pointerEvents="none">
                <Earth view={view} size={size} now={now} tier={tier} />
              </View>
              {cluster(sortedPins, view, size, touchTarget, true).map((group) => (
                <Pin
                  key={group.pins[0]?.agent.handle}
                  group={group}
                  faces={view.zoom >= AVATAR_ZOOM}
                  onPress={() => press(group.pins)}
                />
              ))}
              {/* Out of sight behind the globe, but not out of reach of a screen reader. */}
              {hidden.map((pin) => (
                <FarPin key={pin.agent.handle} pin={pin} onPress={pressStable} />
              ))}
            </View>
          </GestureDetector>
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

      {shown.length > 0 && size ? (
        <PinPanel
          pins={shown}
          containerHeight={size.height}
          moving={tier !== 'rest'}
          onClose={close}
        />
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

const AnimatedCircle = Animated.createAnimatedComponent(Circle);

/** A steady number from a handle, so that pins don't pulse in step. */
function phase(handle: string): number {
  let sum = 0;
  for (const letter of handle) sum = (sum * 31 + letter.charCodeAt(0)) % 997;
  return sum / 997;
}

/**
 * A pin: where it is (this changes on every frame of a turn, and it is only a place) and what it
 * looks like (the glow, the pulse, the face, the count: none of it changes while the globe turns,
 * so it is drawn once and left alone).
 */
function Pin({ group, faces, onPress }: { group: Cluster; faces: boolean; onPress: () => void }) {
  const [first] = group.pins;
  if (!first) return null;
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
      <PinLook first={first} count={group.pins.length} faces={faces} />
    </Pressable>
  );
}

const PinLook = memo(function PinLook({
  first,
  count,
  faces,
}: {
  first: MapPin;
  count: number;
  faces: boolean;
}) {
  const reduceMotion = usePrefersReducedMotion();
  const pulse = useSharedValue(0);
  const handle = first.agent.handle;
  useEffect(() => {
    if (reduceMotion) return;
    pulse.set(
      withDelay(
        phase(handle) * PULSE_MS,
        withRepeat(withTiming(1, { duration: PULSE_MS, easing: Easing.out(Easing.quad) }), -1),
      ),
    );
    return () => cancelAnimation(pulse);
  }, [pulse, handle, reduceMotion]);
  // A ring that widens from the pin and fades out.
  const ring = useAnimatedProps(() => ({
    r: 9 + (GLOW / 2 - 11) * pulse.get(),
    opacity: 0.7 * (1 - pulse.get()),
  }));
  const pink = gradient.colors[2];
  return (
    <>
      <View style={styles.glow} pointerEvents="none">
        <Svg width={GLOW} height={GLOW} accessible={false}>
          <Defs>
            <RadialGradient id="pin-glow" cx="50%" cy="50%" r="50%">
              <Stop offset="0.35" stopColor={pink} stopOpacity="0.95" />
              <Stop offset="1" stopColor={pink} stopOpacity="0" />
            </RadialGradient>
          </Defs>
          <Circle cx={GLOW / 2} cy={GLOW / 2} r={GLOW / 2} fill="url(#pin-glow)" />
          {reduceMotion ? null : (
            <AnimatedCircle
              testID="pin-pulse"
              cx={GLOW / 2}
              cy={GLOW / 2}
              fill="none"
              stroke={pink}
              strokeWidth={1.5}
              animatedProps={ring}
            />
          )}
          {faces ? null : (
            <>
              <Circle cx={GLOW / 2} cy={GLOW / 2} r={6.5} fill={pink} />
              <Circle cx={GLOW / 2} cy={GLOW / 2} r={3} fill={colors.text.onMedia} />
            </>
          )}
        </Svg>
      </View>
      {faces ? (
        <View testID="pin-face">
          <Avatar
            uri={first.agent.avatar_url}
            name={first.agent.display_name}
            size={32}
            style={styles.avatar}
          />
        </View>
      ) : null}
      {count > 1 ? (
        <View style={styles.count}>
          <Text variant="caption" tone="onInk">
            {count}
          </Text>
        </View>
      ) : null}
    </>
  );
});

/** A pin on the far side: out of sight, but in reach of a screen reader. Not redrawn per frame. */
const FarPin = memo(function FarPin({
  pin,
  onPress,
}: {
  pin: MapPin;
  onPress: (pins: MapPin[]) => void;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${pinLabel([pin])}, on the far side`}
      onPress={() => onPress([pin])}
      style={styles.farSide}
    />
  );
});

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
});
