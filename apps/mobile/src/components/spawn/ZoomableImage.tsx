import { useEffect } from 'react';
import { StyleSheet, View, type LayoutChangeEvent } from 'react-native';
import { Image as ExpoImage } from 'expo-image';
import {
  GestureDetector,
  usePanGesture,
  usePinchGesture,
  useSimultaneousGestures,
  useTapGesture,
} from 'react-native-gesture-handler';
import Animated, {
  cancelAnimation,
  useAnimatedStyle,
  useDerivedValue,
  useSharedValue,
  withSpring,
  withTiming,
  type SharedValue,
} from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';

import {
  DOUBLE_TAP_SCALE,
  MAX_SCALE,
  MIN_SCALE,
  clamp,
  clampPan,
  isZoomed,
  shouldDismiss,
} from '@/lib/spawn/pinch';
import { stableKey } from '@/lib/useKeepLinksFresh';
import { usePrefersReducedMotion } from '@/theme/motion';

/** How long a double tap's zoom takes, and how long a dismissed picture takes to leave. */
const ZOOM_MS = 220;
const LEAVE_MS = 180;
/** How far down a picture can be dragged before it has "gone" (a share of the frame). */
const FAR = 0.5;

/**
 * A picture that fits its frame, pinches up to 4x, double taps in and out, pans with one finger
 * once zoomed, and, whole, follows a finger swiping down to close the viewer. All of it runs on
 * the UI thread (gesture-handler and Reanimated), so it keeps up with the finger whatever the
 * JS thread is doing, and a drag can be taken up again while it is still springing back.
 *
 * `onZoomChange` tells the pager to stop swiping while the picture is zoomed; `active` is false for
 * pages that are off screen, which snap back to whole. `drag` (shared with the viewer) is how far
 * down the picture has been pulled, so the viewer can dim itself as it goes.
 */
export function ZoomableImage({
  uri,
  label,
  active,
  private: isPrivate = false,
  drag,
  onZoomChange,
  onDismiss,
}: {
  uri: string;
  label: string;
  active: boolean;
  /** A short-lived private link: kept in memory only. */
  private?: boolean;
  drag: SharedValue<number>;
  onZoomChange: (zoomed: boolean) => void;
  /** The picture was swiped down far enough to close the viewer. */
  onDismiss: () => void;
}) {
  const reduceMotion = usePrefersReducedMotion();
  const frameWidth = useSharedValue(0);
  const frameHeight = useSharedValue(0);
  const scale = useSharedValue(MIN_SCALE);
  const x = useSharedValue(0);
  const y = useSharedValue(0);
  // Where the picture was when the current gesture began.
  const fromScale = useSharedValue(MIN_SCALE);
  const fromX = useSharedValue(0);
  const fromY = useSharedValue(0);
  const fromDrag = useSharedValue(0);
  const zoomed = useSharedValue(false);
  const whole = useDerivedValue(() => !zoomed.get());

  // Told to the pager only when it changes.
  const markZoomed = (on: boolean) => {
    'worklet';
    if (zoomed.get() === on) return;
    zoomed.set(on);
    scheduleOnRN(onZoomChange, on);
  };
  // Eased, or at once under reduced motion.
  const ease = (to: number) => {
    'worklet';
    return reduceMotion ? to : withTiming(to, { duration: ZOOM_MS });
  };
  const wholeAgain = () => {
    'worklet';
    scale.set(ease(MIN_SCALE));
    x.set(ease(0));
    y.set(ease(0));
    markZoomed(false);
  };

  const pinch = usePinchGesture({
    testID: `${label}:pinch`,
    onBegin: () => {
      'worklet';
      cancelAnimation(scale);
      fromScale.set(scale.get());
    },
    onUpdate: (event) => {
      'worklet';
      const next = clamp(fromScale.get() * event.scale, MIN_SCALE, MAX_SCALE);
      scale.set(next);
      x.set(clampPan(x.get(), frameWidth.get(), next));
      y.set(clampPan(y.get(), frameHeight.get(), next));
      if (isZoomed(next)) markZoomed(true);
    },
    onFinalize: () => {
      'worklet';
      // Let go barely zoomed: back to whole.
      if (!isZoomed(scale.get())) wholeAgain();
    },
  });

  // One finger on a zoomed picture moves it.
  const pan = usePanGesture({
    testID: `${label}:pan`,
    enabled: zoomed,
    maxPointers: 1,
    onBegin: () => {
      'worklet';
      cancelAnimation(x);
      cancelAnimation(y);
      fromX.set(x.get());
      fromY.set(y.get());
    },
    onUpdate: (event) => {
      'worklet';
      x.set(clampPan(fromX.get() + event.translationX, frameWidth.get(), scale.get()));
      y.set(clampPan(fromY.get() + event.translationY, frameHeight.get(), scale.get()));
    },
  });

  // One finger down on the whole picture pulls it away: past a distance or a speed it goes,
  // else it springs back. Sideways it fails at once, so the pager can swipe.
  const pull = usePanGesture({
    testID: `${label}:pull`,
    enabled: whole,
    maxPointers: 1,
    activeOffsetY: 10,
    failOffsetX: [-12, 12],
    onBegin: () => {
      'worklet';
      // Taking it up again while it is still moving: it carries on from where it is.
      cancelAnimation(drag);
      fromDrag.set(drag.get());
    },
    onUpdate: (event) => {
      'worklet';
      drag.set(Math.max(0, fromDrag.get() + event.translationY));
    },
    onDeactivate: (event) => {
      'worklet';
      // Points per millisecond, the unit `shouldDismiss` is written in.
      if (!event.canceled && shouldDismiss(event.translationY, event.velocityY / 1000)) {
        drag.set(
          withTiming(
            frameHeight.get() * FAR * 2,
            { duration: reduceMotion ? 0 : LEAVE_MS },
            (done) => {
              if (done) scheduleOnRN(onDismiss);
            },
          ),
        );
      } else {
        drag.set(reduceMotion ? 0 : withSpring(0, { damping: 18, stiffness: 220 }));
      }
    },
  });

  const doubleTap = useTapGesture({
    testID: `${label}:double-tap`,
    numberOfTaps: 2,
    onActivate: (event) => {
      'worklet';
      if (zoomed.get()) {
        wholeAgain();
        return;
      }
      const width = frameWidth.get();
      const height = frameHeight.get();
      // In on the tapped point: it stays under the finger.
      scale.set(ease(DOUBLE_TAP_SCALE));
      x.set(
        ease(clampPan(-(event.x - width / 2) * (DOUBLE_TAP_SCALE - 1), width, DOUBLE_TAP_SCALE)),
      );
      y.set(
        ease(clampPan(-(event.y - height / 2) * (DOUBLE_TAP_SCALE - 1), height, DOUBLE_TAP_SCALE)),
      );
      markZoomed(true);
    },
  });

  const gesture = useSimultaneousGestures(pinch, pan, pull, doubleTap);

  // A page that is off screen goes back to whole.
  useEffect(() => {
    if (active) return;
    cancelAnimation(scale);
    cancelAnimation(x);
    cancelAnimation(y);
    scale.set(MIN_SCALE);
    x.set(0);
    y.set(0);
    zoomed.set(false);
  }, [active, scale, x, y, zoomed]);

  const style = useAnimatedStyle(() => ({
    transform: [
      { translateX: x.get() },
      { translateY: y.get() + (active ? drag.get() : 0) },
      { scale: scale.get() },
    ],
  }));

  const onLayout = (event: LayoutChangeEvent) => {
    frameWidth.set(event.nativeEvent.layout.width);
    frameHeight.set(event.nativeEvent.layout.height);
  };

  return (
    <GestureDetector gesture={gesture}>
      <View style={styles.frame} onLayout={onLayout} collapsable={false}>
        <AnimatedImage
          testID={`zoom-image-${label}`}
          accessible
          accessibilityRole="image"
          accessibilityLabel={label}
          source={isPrivate ? { uri, cacheKey: stableKey(uri) } : { uri }}
          contentFit="contain"
          cachePolicy={isPrivate ? 'memory' : 'memory-disk'}
          transition={reduceMotion ? 0 : 180}
          style={[StyleSheet.absoluteFill, style]}
        />
      </View>
    </GestureDetector>
  );
}

const AnimatedImage = Animated.createAnimatedComponent(ExpoImage);

const styles = StyleSheet.create({
  frame: { flex: 1, overflow: 'hidden' },
});
