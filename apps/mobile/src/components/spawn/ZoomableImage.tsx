import { useEffect, useState } from 'react';
import {
  Animated,
  PanResponder,
  StyleSheet,
  View,
  type GestureResponderEvent,
  type LayoutChangeEvent,
} from 'react-native';

import { MIN_SCALE, clampPan, distance, isZoomed, pinchScale, type Point } from '@/lib/spawn/pinch';

/** How many fingers are down (a test library probes the handlers without an event). */
function touching(event: GestureResponderEvent | undefined): number {
  return event?.nativeEvent?.touches?.length ?? 0;
}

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

  readonly responder = PanResponder.create({
    // Two fingers are always ours (a pinch); one finger only when zoomed (a pan).
    onStartShouldSetPanResponder: (e) => touching(e) >= 2,
    onMoveShouldSetPanResponder: (e, g) =>
      touching(e) >= 2 || (isZoomed(this.at.scale) && Math.abs(g.dx) + Math.abs(g.dy) > 2),
    onMoveShouldSetPanResponderCapture: (e) => touching(e) >= 2,
    onPanResponderGrant: () => {
      this.start = { ...this.at, gap: 0 };
    },
    onPanResponderMove: (e, g) => this.move(e, g.dx, g.dy),
    onPanResponderRelease: () => this.release(),
    onPanResponderTerminate: () => this.release(),
    onPanResponderTerminationRequest: () => !isZoomed(this.at.scale),
  });

  /** `listener` is told whenever the picture becomes zoomed, or whole again. */
  listen(listener: (zoomed: boolean) => void) {
    this.onZoomChange = listener;
  }

  setFrame(width: number, height: number) {
    this.frame = { width, height };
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
    }
  }

  private release() {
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
  onZoomChange,
}: {
  uri: string;
  label: string;
  active: boolean;
  onZoomChange: (zoomed: boolean) => void;
}) {
  const [pad] = useState(() => new ZoomPad());
  useEffect(() => {
    pad.listen(onZoomChange);
  }, [pad, onZoomChange]);
  useEffect(() => {
    if (!active) pad.reset();
  }, [pad, active]);

  const onLayout = (event: LayoutChangeEvent) => {
    const { width, height } = event.nativeEvent.layout;
    pad.setFrame(width, height);
  };

  return (
    <View style={styles.frame} onLayout={onLayout} {...pad.responder.panHandlers}>
      <Animated.Image
        testID={`zoom-image-${label}`}
        accessible
        accessibilityRole="image"
        accessibilityLabel={label}
        source={{ uri }}
        resizeMode="contain"
        style={[
          StyleSheet.absoluteFill,
          { transform: [{ translateX: pad.x }, { translateY: pad.y }, { scale: pad.scale }] },
        ]}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  frame: { flex: 1, overflow: 'hidden' },
});
