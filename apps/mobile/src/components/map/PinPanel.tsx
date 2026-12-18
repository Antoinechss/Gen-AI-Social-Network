import { memo, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { GestureDetector, usePanGesture } from 'react-native-gesture-handler';
import Animated, {
  cancelAnimation,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
} from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';

import type { MapPin } from '@/api/types';
import { panelHeights, settle, type PanelHeight } from '@/lib/map/panel';
import { colors, radius, sheetGrabber, space } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { GlassSurface, useReduceTransparency } from '../Glass';
import { IconButton } from '../ui';
import { PlaceRow } from './PlaceRow';

/**
 * Who is at the pin that was pressed, on a frosted glass panel over the bottom of the globe that
 * is dragged between three heights (small, half, full), like Apple Maps. It opens small, so the
 * globe stays in sight and in reach behind it; the globe still turns above it at the small and
 * half heights. Only the top of it (handle and title) drags, so the list inside scrolls on its own.
 */
export const PinPanel = memo(function PinPanel({
  pins,
  containerHeight,
  moving = false,
  onClose,
}: {
  pins: MapPin[];
  /** The globe's height: the panel's heights are shares of it. */
  containerHeight: number;
  /**
   * The globe is moving behind the panel. Glass has to be drawn again for every frame of what is
   * behind it, which costs the globe its smoothness, so for as long as it moves the panel is a
   * dark flat surface, and the glass comes back when it stops.
   */
  moving?: boolean;
  onClose: () => void;
}) {
  const reduceMotion = usePrefersReducedMotion();
  const solid = useReduceTransparency();
  const snaps = panelHeights(containerHeight);
  const height = useSharedValue(snaps.small);
  const from = useSharedValue(0);
  const [level, setLevel] = useState<PanelHeight>('small');

  const drag = usePanGesture({
    testID: 'pin-panel-drag',
    maxPointers: 1,
    activeOffsetY: [-8, 8],
    failOffsetX: [-24, 24],
    onBegin: () => {
      'worklet';
      cancelAnimation(height);
      from.set(height.get());
    },
    onUpdate: (event) => {
      'worklet';
      const next = from.get() - event.translationY;
      height.set(Math.min(snaps.full, Math.max(snaps.small * 0.85, next)));
    },
    onDeactivate: (event) => {
      'worklet';
      const rest = settle(height.get(), event.velocityY / 1000, snaps);
      height.set(
        reduceMotion ? snaps[rest] : withSpring(snaps[rest], { damping: 30, stiffness: 320 }),
      );
      scheduleOnRN(setLevel, rest);
    },
  });
  const sized = useAnimatedStyle(() => ({ height: height.get() }));

  const tone = solid ? colors.text.primary : colors.text.onMedia;
  return (
    <Animated.View testID="pin-bubble" style={[styles.panel, sized]}>
      <GlassSurface radius={radius.lg} strength="regular" visible={!moving} style={styles.glass}>
        {moving ? <View testID="panel-flat" pointerEvents="none" style={styles.flat} /> : null}
        <GestureDetector gesture={drag}>
          <View collapsable={false} style={styles.top}>
            <View
              accessible
              accessibilityRole="adjustable"
              accessibilityLabel="Panel height"
              accessibilityValue={{ text: level }}
              accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
              onAccessibilityAction={(event) => {
                const order: PanelHeight[] = ['small', 'half', 'full'];
                const at = order.indexOf(level);
                const next =
                  order[
                    Math.min(
                      2,
                      Math.max(0, at + (event.nativeEvent.actionName === 'increment' ? 1 : -1)),
                    )
                  ] ?? level;
                height.set(
                  reduceMotion
                    ? snaps[next]
                    : withSpring(snaps[next], { damping: 30, stiffness: 320 }),
                );
                setLevel(next);
              }}
              style={[styles.grabber, { backgroundColor: tone }]}
            />
            <View style={styles.close}>
              <IconButton icon="close" label="Close" color={tone} onPress={onClose} />
            </View>
          </View>
        </GestureDetector>
        <ScrollView style={styles.list} showsVerticalScrollIndicator={false}>
          {pins.map((pin) => (
            <PlaceRow key={pin.agent.handle} pin={pin} onGlass={!solid} />
          ))}
        </ScrollView>
      </GlassSurface>
    </Animated.View>
  );
});

const styles = StyleSheet.create({
  panel: { position: 'absolute', left: 0, right: 0, bottom: 0 },
  glass: {
    flex: 1,
    alignItems: 'stretch',
    justifyContent: 'flex-start',
    borderBottomLeftRadius: 0,
    borderBottomRightRadius: 0,
    overflow: 'hidden',
  },
  flat: { ...StyleSheet.absoluteFill, backgroundColor: colors.scrim },
  top: { minHeight: 44, justifyContent: 'center' },
  grabber: {
    alignSelf: 'center',
    width: sheetGrabber.width,
    height: sheetGrabber.height,
    borderRadius: sheetGrabber.height / 2,
    opacity: 0.6,
  },
  close: { position: 'absolute', right: space.xs, top: 0 },
  list: { flex: 1 },
});
