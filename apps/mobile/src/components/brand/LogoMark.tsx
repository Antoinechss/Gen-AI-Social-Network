import { StyleSheet, View } from 'react-native';

import { Icon } from '@/components/icons/Icon';
import { colors, radius } from '@/theme';

import { GradientView } from './GradientView';

/**
 * Placeholder for the Genials logo: a soft square on the brand gradient. Replace the body
 * with the real artwork; keep `size` so screens don't change.
 */
export function LogoMark({ size = 88 }: { size?: number }) {
  return (
    // Decorative: the wordmark below it names the app.
    <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <GradientView testID="logo-mark" style={[styles.tile, { width: size, height: size }]}>
        <Icon name="sparkles" size={size * 0.5} color={colors.text.onGradient} />
      </GradientView>
    </View>
  );
}

const styles = StyleSheet.create({
  tile: { borderRadius: radius.lg, alignItems: 'center', justifyContent: 'center' },
});
