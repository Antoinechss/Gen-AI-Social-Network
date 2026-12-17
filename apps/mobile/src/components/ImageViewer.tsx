import { useRef, useState, type ComponentRef, type ReactNode } from 'react';
import {
  Modal,
  ScrollView,
  StyleSheet,
  View,
  useWindowDimensions,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import Animated, { useAnimatedStyle, useSharedValue } from 'react-native-reanimated';
import { SafeAreaProvider, useSafeAreaInsets } from 'react-native-safe-area-context';

import { Icon } from '@/components/icons/Icon';
import { Text, Tap } from '@/components/ui';
import { dimFor } from '@/lib/spawn/pinch';
import { colors, radius, space, touchTarget } from '@/theme';

import { ZoomableImage } from './spawn/ZoomableImage';

/** The least room kept above the buttons: the status bar, if the phone reported no inset. */
const MIN_TOP = 20;

export type ViewerImage = {
  id: string;
  /** Missing while it isn't known yet (a look not drawn): the page stays empty. */
  url?: string;
  /** What a screen reader says: alt text, "Look 2", an angle. */
  label: string;
  /** A short-lived private link: kept in memory only, never on disk. */
  private?: boolean;
};

/**
 * Pictures full screen, in a modal of their own: swipe between them, pinch or double tap to
 * zoom, swipe down or the X (or Android's back) to close. `footer` is drawn over the bottom
 * (the pick screen's "Choose" button).
 */
export function ImageViewer({
  images,
  start,
  title,
  footer,
  onClose,
  onIndexChange,
  testID = 'image-viewer',
  pagerTestID = 'image-pager',
}: {
  images: ViewerImage[];
  /** Index of the picture that was tapped. */
  start: number;
  /** The line over the picture, for the one on screen: "Look 2 of 3". */
  title: (index: number, total: number) => string;
  footer?: (current: ViewerImage | undefined, index: number) => ReactNode;
  onClose: () => void;
  /** The picture on screen changed (swiped to). */
  onIndexChange?: (index: number) => void;
  testID?: string;
  pagerTestID?: string;
}) {
  return (
    <Modal
      testID={testID}
      visible
      animationType="fade"
      // The backdrop is drawn by the viewer (it dims as the picture is pulled down), and what
      // is behind shows through.
      transparent
      statusBarTranslucent
      // Android's back button, and the system's way of closing a modal.
      onRequestClose={onClose}
      supportedOrientations={['portrait', 'landscape']}
    >
      {/* A modal is its own window: it measures its own notch and home bar. */}
      <SafeAreaProvider>
        {/* A modal is its own native root: gesture-handler needs one in it. */}
        <GestureHandlerRootView style={styles.root}>
          <Viewer
            images={images}
            start={start}
            title={title}
            footer={footer}
            onClose={onClose}
            onIndexChange={onIndexChange}
            pagerTestID={pagerTestID}
          />
        </GestureHandlerRootView>
      </SafeAreaProvider>
    </Modal>
  );
}

function Viewer({
  images,
  start,
  title,
  footer,
  onClose,
  onIndexChange,
  pagerTestID,
}: {
  images: ViewerImage[];
  start: number;
  title: (index: number, total: number) => string;
  footer?: (current: ViewerImage | undefined, index: number) => ReactNode;
  onClose: () => void;
  onIndexChange?: (index: number) => void;
  pagerTestID: string;
}) {
  const { width, height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [index, setIndex] = useState(start);
  // A zoomed picture is panned, not swiped: the pager waits until it is whole again.
  const [zoomed, setZoomed] = useState(false);
  const pager = useRef<ComponentRef<typeof ScrollView>>(null);
  // How far the picture on screen has been pulled down (shared with it, on the UI thread).
  const drag = useSharedValue(0);
  const fade = useAnimatedStyle(() => ({ opacity: dimFor(drag.get(), height) }));

  const settle = (event: NativeSyntheticEvent<NativeScrollEvent>) => {
    const page = Math.round(event.nativeEvent.contentOffset.x / (width || 1));
    const next = Math.min(images.length - 1, Math.max(0, page));
    setIndex(next);
    onIndexChange?.(next);
  };

  const current = images[index];

  return (
    <View style={styles.screen}>
      <StatusBar style="light" />
      <Animated.View
        pointerEvents="none"
        testID="viewer-backdrop"
        style={[StyleSheet.absoluteFill, styles.backdrop, fade]}
      />
      <ScrollView
        ref={pager}
        horizontal
        pagingEnabled
        scrollEnabled={!zoomed}
        showsHorizontalScrollIndicator={false}
        contentOffset={{ x: start * width, y: 0 }}
        onLayout={() => pager.current?.scrollTo({ x: start * width, y: 0, animated: false })}
        onMomentumScrollEnd={settle}
        testID={pagerTestID}
      >
        {images.map((image, i) => (
          <View key={image.id} style={{ width }}>
            {image.url ? (
              <ZoomableImage
                uri={image.url}
                label={image.label}
                active={i === index}
                private={image.private}
                drag={drag}
                onZoomChange={(on) => {
                  if (i === index) setZoomed(on);
                }}
                onDismiss={onClose}
              />
            ) : null}
          </View>
        ))}
      </ScrollView>
      <Animated.View
        testID="viewer-top"
        style={[styles.top, { paddingTop: Math.max(insets.top, MIN_TOP) + space.sm }, fade]}
        pointerEvents="box-none"
      >
        {images.length > 1 || footer ? (
          <View style={styles.counter}>
            <Text variant="bodyStrong" tone="onMedia" accessibilityLiveRegion="polite">
              {title(index, images.length)}
            </Text>
          </View>
        ) : (
          <View />
        )}
        <Tap
          accessibilityRole="button"
          accessibilityLabel="Close"
          onPress={onClose}
          hitSlop={space.sm}
          style={styles.close}
        >
          <Icon name="close" size={24} color={colors.text.onMedia} />
        </Tap>
      </Animated.View>
      {footer ? (
        <Animated.View
          testID="viewer-bottom"
          style={[styles.bottom, { paddingBottom: insets.bottom + space.lg }, fade]}
        >
          {footer(current, index)}
        </Animated.View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1 },
  screen: { flex: 1 },
  backdrop: { backgroundColor: colors.bg.media },
  top: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: space.lg,
  },
  counter: {
    minHeight: touchTarget,
    justifyContent: 'center',
    paddingHorizontal: space.md,
    borderRadius: radius.lg,
    backgroundColor: colors.mediaChip.bg,
  },
  close: {
    width: touchTarget + space.xs,
    height: touchTarget + space.xs,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.mediaChip.border,
    backgroundColor: colors.mediaChip.bg,
  },
  bottom: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    right: 0,
    paddingHorizontal: space.lg,
  },
});
