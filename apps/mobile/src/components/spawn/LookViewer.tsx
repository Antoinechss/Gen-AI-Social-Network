import { useRef, useState, type ComponentRef } from 'react';
import {
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
  useWindowDimensions,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from 'react-native';
import { SafeAreaProvider, useSafeAreaInsets } from 'react-native-safe-area-context';

import { Icon } from '@/components/icons/Icon';
import { Button, Text } from '@/components/ui';
import { colors, radius, space, touchTarget } from '@/theme';

import { ZoomableImage } from './ZoomableImage';

/** The least room kept above the buttons: the status bar, if the phone reported no inset. */
const MIN_TOP = 20;

export type ViewerLook = { id: string; image_url?: string };

/**
 * The candidate looks full screen: swipe between them, pinch to zoom, close to go back.
 * Choosing a look from here selects it on the pick screen and closes.
 */
export function LookViewer({
  looks,
  start,
  chosenId,
  onChoose,
  onClose,
}: {
  looks: ViewerLook[];
  /** Index of the look that was tapped. */
  start: number;
  /** The look picked so far, if any. */
  chosenId: string | null;
  onChoose: (id: string) => void;
  onClose: () => void;
}) {
  return (
    <Modal
      testID="look-viewer"
      visible
      animationType="fade"
      statusBarTranslucent
      // Android's back button, and the system's way of closing a modal.
      onRequestClose={onClose}
      supportedOrientations={['portrait', 'landscape']}
    >
      {/* A modal is its own window: it measures its own notch and home bar. */}
      <SafeAreaProvider>
        <Viewer
          looks={looks}
          start={start}
          chosenId={chosenId}
          onChoose={onChoose}
          onClose={onClose}
        />
      </SafeAreaProvider>
    </Modal>
  );
}

function Viewer({
  looks,
  start,
  chosenId,
  onChoose,
  onClose,
}: {
  looks: ViewerLook[];
  start: number;
  chosenId: string | null;
  onChoose: (id: string) => void;
  onClose: () => void;
}) {
  const { width } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const [index, setIndex] = useState(start);
  // A zoomed picture is panned, not swiped: the pager waits until it is whole again.
  const [zoomed, setZoomed] = useState(false);
  const pager = useRef<ComponentRef<typeof ScrollView>>(null);

  const settle = (event: NativeSyntheticEvent<NativeScrollEvent>) => {
    const page = Math.round(event.nativeEvent.contentOffset.x / (width || 1));
    setIndex(Math.min(looks.length - 1, Math.max(0, page)));
  };

  const current = looks[index];
  const chosen = current !== undefined && current.id === chosenId;
  const label = `Look ${index + 1}`;

  return (
    <View style={styles.screen}>
      <ScrollView
        ref={pager}
        horizontal
        pagingEnabled
        scrollEnabled={!zoomed}
        showsHorizontalScrollIndicator={false}
        contentOffset={{ x: start * width, y: 0 }}
        onLayout={() => pager.current?.scrollTo({ x: start * width, y: 0, animated: false })}
        onMomentumScrollEnd={settle}
        testID="look-pager"
      >
        {looks.map((look, i) => (
          <View key={look.id} style={{ width }}>
            {look.image_url ? (
              <ZoomableImage
                uri={look.image_url}
                label={`Look ${i + 1}`}
                active={i === index}
                onZoomChange={(on) => {
                  if (i === index) setZoomed(on);
                }}
                onDismiss={onClose}
              />
            ) : null}
          </View>
        ))}
      </ScrollView>
      <View
        testID="viewer-top"
        style={[styles.top, { paddingTop: Math.max(insets.top, MIN_TOP) + space.sm }]}
        pointerEvents="box-none"
      >
        <View style={styles.counter}>
          <Text variant="bodyStrong" tone="onMedia" accessibilityLiveRegion="polite">
            {`Look ${index + 1} of ${looks.length}`}
          </Text>
        </View>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Close"
          onPress={onClose}
          hitSlop={space.sm}
          style={styles.close}
        >
          <Icon name="close" size={24} color={colors.text.onMedia} />
        </Pressable>
      </View>
      <View
        testID="viewer-bottom"
        style={[styles.bottom, { paddingBottom: insets.bottom + space.lg }]}
      >
        <Button
          title={chosen ? `${label} chosen` : `Choose ${label.toLowerCase()}`}
          variant="secondary"
          onPress={() => {
            if (current) onChoose(current.id);
          }}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg.media },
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
