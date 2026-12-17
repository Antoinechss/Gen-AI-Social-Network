import { StyleSheet, View, type ViewStyle } from 'react-native';
import Animated, { type AnimatedStyle } from 'react-native-reanimated';

import { Photo } from '@/components/Photo';
import { colors } from '@/theme';

/** How soft the backdrop is. */
const BLUR = 40;

/**
 * The picked look on a full screen. A look is 4:5, much wider than a phone, so filling the
 * screen with it would cut the character off at both sides: it is shown whole, over a soft,
 * darkened copy of itself that fills the rest.
 */
export function FramedLook({
  uri,
  name,
  motion,
}: {
  uri: string;
  name: string;
  /** How the look moves, if it does; the backdrop stays still. */
  motion?: AnimatedStyle<ViewStyle>;
}) {
  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="none">
      <Photo uri={uri} private blurRadius={BLUR} style={StyleSheet.absoluteFill} />
      <View style={[StyleSheet.absoluteFill, styles.dim]} />
      <Animated.View testID="stage-look-motion" style={[styles.frame, motion]}>
        <Photo
          testID="stage-look"
          accessible
          accessibilityRole="image"
          accessibilityLabel={`${name}’s look`}
          uri={uri}
          private
          fit="contain"
          style={StyleSheet.absoluteFill}
        />
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  dim: { backgroundColor: colors.mediaChip.bg },
  // Above the words and buttons, which take the lower part.
  frame: { position: 'absolute', top: '10%', bottom: '24%', left: 0, right: 0 },
});
