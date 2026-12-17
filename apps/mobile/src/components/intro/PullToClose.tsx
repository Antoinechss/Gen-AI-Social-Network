import type { ReactNode } from 'react';
import { StyleSheet, useWindowDimensions } from 'react-native';
import { GestureDetector, usePanGesture } from 'react-native-gesture-handler';
import Animated, {
  cancelAnimation,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  withTiming,
  type SharedValue,
} from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';

import { shouldDismiss } from '@/lib/spawn/pinch';
import { usePrefersReducedMotion } from '@/theme/motion';

/** How long it takes to leave the screen once let go far enough. */
const LEAVE_MS = 200;

/**
 * A full screen that is pulled down to close: it follows the finger (`drag`, shared so the
 * screen can dim what is behind), leaves past a distance or a speed, and springs back otherwise.
 * Sideways it fails at once.
 */
export function PullToClose({
  drag,
  onClose,
  children,
}: {
  drag: SharedValue<number>;
  onClose: () => void;
  children: ReactNode;
}) {
  const { height } = useWindowDimensions();
  const reduceMotion = usePrefersReducedMotion();
  const from = useSharedValue(0);
  const pull = usePanGesture({
    testID: 'pull-to-close',
    maxPointers: 1,
    activeOffsetY: 10,
    failOffsetX: [-12, 12],
    onBegin: () => {
      'worklet';
      // Taken up again while it is still moving: it carries on from where it is.
      cancelAnimation(drag);
      from.set(drag.get());
    },
    onUpdate: (event) => {
      'worklet';
      drag.set(Math.max(0, from.get() + event.translationY));
    },
    onDeactivate: (event) => {
      'worklet';
      // Points per millisecond, the unit `shouldDismiss` is written in.
      if (!event.canceled && shouldDismiss(event.translationY, event.velocityY / 1000)) {
        drag.set(
          withTiming(height, { duration: reduceMotion ? 0 : LEAVE_MS }, (done) => {
            if (done) scheduleOnRN(onClose);
          }),
        );
      } else {
        drag.set(reduceMotion ? 0 : withSpring(0, { damping: 18, stiffness: 220 }));
      }
    },
  });
  const moved = useAnimatedStyle(() => ({ transform: [{ translateY: drag.get() }] }));

  return (
    <GestureDetector gesture={pull}>
      <Animated.View testID="pull-to-close-frame" style={[styles.fill, moved]}>
        {children}
      </Animated.View>
    </GestureDetector>
  );
}

const styles = StyleSheet.create({ fill: { flex: 1 } });
