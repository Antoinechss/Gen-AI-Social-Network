import { useEffect, useState } from 'react';
import {
  Animated,
  PanResponder,
  StyleSheet,
  View,
  type GestureResponderEvent,
  type LayoutChangeEvent,
} from 'react-native';
import { Image as ExpoImage } from 'expo-image';

import { Tap } from '@/components/ui';
import { useTaps } from '@/lib/useTaps';
import { usePrefersReducedMotion } from '@/theme/motion';

import {
  DOUBLE_TAP_SCALE,
  MIN_SCALE,
  clampPan,
  distance,
  isDownwardDrag,
  isZoomed,
  pinchScale,
  shouldDismiss,
  type Point,
} from '@/lib/spawn/pinch';

/** How many fingers are down (a test library probes the handlers without an event). */
function touching(event: GestureResponderEvent | undefined): number {
  return event?.nativeEvent?.touches?.length ?? 0;
}

const AnimatedImage = Animated.createAnimatedComponent(ExpoImage);

/** How long a double tap's zoom takes. */
const ZOOM_MS = 220;

function fingers(event: GestureResponderEvent): Point[] {
  return event.nativeEvent.touches.map((t) => ({ x: t.pageX, y: t.pageY }));
}

type Place = { scale: number; x: number; y: number };

/**
 * One picture's zoom: where it is, the gesture that moves it, and the Animated values the
 * image is drawn with. Built on React Native's own responder (no gesture library).
 */
class ZoomPad {
  readonly scale = new Animated.Value(1);
  readonly x = new Animated.Value(0);
  readonly y = new Animated.Value(0);
  private onZoomChange: (zoomed: boolean) => void = () => undefined;
  private frame = { width: 0, height: 0 };
  // Where the picture is between gestures, and where this gesture started (`gap` is how far
  // apart the two fingers were, 0 when no pinch is going).
  private at: Place = { scale: MIN_SCALE, x: 0, y: 0 };
  private start: Place & { gap: number } = { scale: MIN_SCALE, x: 0, y: 0, gap: 0 };
  private zoomed = false;
  private onDismiss: () => void = () => undefined;
  // A one-finger swipe down on the whole picture is on its way to closing the viewer.
  private dragging = false;
  private pinched = false;
  private reduceMotion = false;

  readonly responder = PanResponder.create({
    // Two fingers are always ours (a pinch); one finger when zoomed (a pan) or going down on
    // the whole picture (swipe down to close).
    onStartShouldSetPanResponder: (e) => touching(e) >= 2,
    onMoveShouldSetPanResponder: (e, g) =>
      touching(e) >= 2 ||
      (isZoomed(this.at.scale)
        ? Math.abs(g.dx) + Math.abs(g.dy) > 2
        : touching(e) === 1 && isDownwardDrag(g.dx, g.dy)),
    onMoveShouldSetPanResponderCapture: (e) => touching(e) >= 2,
    onPanResponderGrant: () => {
      this.start = { ...this.at, gap: 0 };
      this.dragging = false;
      this.pinched = false;
    },
    onPanResponderMove: (e, g) => this.move(e, g.dx, g.dy),
    onPanResponderRelease: (_e, g) => this.release(g.dy, g.vy),
    onPanResponderTerminate: () => this.release(0, 0),
    onPanResponderTerminationRequest: () => !isZoomed(this.at.scale) && !this.dragging,
  });

  /** `listener` is told whenever the picture becomes zoomed, or whole again; `dismiss`, when it is swiped down far enough to close. */
  listen(listener: (zoomed: boolean) => void, dismiss: () => void) {
    this.onZoomChange = listener;
    this.onDismiss = dismiss;
  }

  setFrame(width: number, height: number) {
    this.frame = { width, height };
  }

  setReduceMotion(reduce: boolean) {
    this.reduceMotion = reduce;
  }

  /**
   * A double tap: zoomed, back to whole; whole, in on the point that was tapped (in the frame's
   * own coordinates), so that point stays under the finger. Eased, or at once under reduced motion.
   */
  toggleZoomAt(x: number, y: number) {
    if (isZoomed(this.at.scale)) {
      this.glideTo({ scale: MIN_SCALE, x: 0, y: 0 });
      return;
    }
    const { width, height } = this.frame;
    const scale = DOUBLE_TAP_SCALE;
    this.glideTo({
      scale,
      x: clampPan(-(x - width / 2) * (scale - 1), width, scale),
      y: clampPan(-(y - height / 2) * (scale - 1), height, scale),
    });
  }

  private glideTo(next: Place) {
    if (this.reduceMotion) {
      this.show(next);
      return;
    }
    // The state is the destination from the first frame, so the pager locks at once.
    const zoomed = isZoomed(next.scale);
    this.at = next;
    if (zoomed !== this.zoomed) {
      this.zoomed = zoomed;
      this.onZoomChange(zoomed);
    }
    const to = (value: Animated.Value, toValue: number) =>
      Animated.timing(value, { toValue, duration: ZOOM_MS, useNativeDriver: false });
    Animated.parallel([to(this.scale, next.scale), to(this.x, next.x), to(this.y, next.y)]).start();
  }

  /** Whole again, in the middle. */
  reset() {
    this.show({ scale: MIN_SCALE, x: 0, y: 0 });
  }

  private show(next: Place) {
    this.at = next;
    this.scale.setValue(next.scale);
    this.x.setValue(next.x);
    this.y.setValue(next.y);
    const now = isZoomed(next.scale);
    if (now !== this.zoomed) {
      this.zoomed = now;
      this.onZoomChange(now);
    }
  }

  private move(event: GestureResponderEvent, dx: number, dy: number) {
    const [a, b] = fingers(event);
    if (a && b) {
      this.pinched = true;
      if (this.start.gap === 0) this.start = { ...this.at, gap: distance(a, b) };
      const scale = pinchScale(this.start.scale, this.start.gap, distance(a, b));
      this.show({
        scale,
        x: clampPan(this.at.x, this.frame.width, scale),
        y: clampPan(this.at.y, this.frame.height, scale),
      });
    } else if (a && this.start.gap !== 0) {
      // A finger lifted mid-pinch: carry on from here as a pan, from the next move.
      this.start = { ...this.at, gap: 0 };
    } else if (a && isZoomed(this.at.scale)) {
      const { scale } = this.at;
      this.show({
        scale,
        x: clampPan(this.start.x + dx, this.frame.width, scale),
        y: clampPan(this.start.y + dy, this.frame.height, scale),
      });
    } else if (a && !this.pinched) {
      // The whole picture, one finger: it follows a swipe down.
      this.dragging = true;
      this.y.setValue(Math.max(0, dy));
    }
  }

  private release(dy: number, vy: number) {
    if (this.dragging) {
      this.dragging = false;
      if (shouldDismiss(dy, vy)) {
        this.onDismiss();
      } else {
        Animated.timing(this.y, { toValue: 0, duration: 150, useNativeDriver: false }).start();
      }
      return;
    }
    if (!isZoomed(this.at.scale)) this.reset();
  }
}

/**
 * A picture that fits its frame, pinches up to 4x and, once zoomed, pans with one finger.
 * `onZoomChange` tells the pager to stop swiping while the picture is zoomed; `active` is
 * false for pages that are off screen, which snap back to whole.
 */
export function ZoomableImage({
  uri,
  label,
  active,
  private: isPrivate = false,
  onZoomChange,
  onDismiss,
}: {
  uri: string;
  label: string;
  active: boolean;
  /** A short-lived private link: kept in memory only. */
  private?: boolean;
  onZoomChange: (zoomed: boolean) => void;
  /** The picture was swiped down far enough to close the viewer. */
  onDismiss: () => void;
}) {
  const [pad] = useState(() => new ZoomPad());
  const reduceMotion = usePrefersReducedMotion();
  useEffect(() => pad.setReduceMotion(reduceMotion), [pad, reduceMotion]);
  const press = useTaps({ onDoubleTap: (x, y) => pad.toggleZoomAt(x, y) });
  useEffect(() => {
    pad.listen(onZoomChange, onDismiss);
  }, [pad, onZoomChange, onDismiss]);
  useEffect(() => {
    if (!active) pad.reset();
  }, [pad, active]);

  const onLayout = (event: LayoutChangeEvent) => {
    const { width, height } = event.nativeEvent.layout;
    pad.setFrame(width, height);
  };

  return (
    // The Tap sees double taps; the frame inside takes the pinches, pans and swipes down.
    <Tap accessible={false} pressedOpacity={1} onPress={press} style={styles.frame}>
      <View style={styles.frame} onLayout={onLayout} {...pad.responder.panHandlers}>
        <AnimatedImage
          testID={`zoom-image-${label}`}
          accessible
          accessibilityRole="image"
          accessibilityLabel={label}
          source={{ uri }}
          contentFit="contain"
          cachePolicy={isPrivate ? 'memory' : 'memory-disk'}
          transition={reduceMotion ? 0 : 180}
          style={[
            StyleSheet.absoluteFill,
            { transform: [{ translateX: pad.x }, { translateY: pad.y }, { scale: pad.scale }] },
          ]}
        />
      </View>
    </Tap>
  );
}

const styles = StyleSheet.create({
  frame: { flex: 1, overflow: 'hidden' },
});
