import type { ReactNode } from 'react';
import type { StyleProp, ViewStyle } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';

import { gradient, textGradient } from '@/theme';

/**
 * The brand gradient (violet, electric blue, hot pink, 135deg). Use sparingly: see
 * apps/mobile/CLAUDE.md. `behindText` takes the deeper stops, for white text.
 */
export function GradientView({
  style,
  children,
  testID,
  behindText = false,
}: {
  style?: StyleProp<ViewStyle>;
  children?: ReactNode;
  testID?: string;
  behindText?: boolean;
}) {
  const brand = behindText ? textGradient : gradient;
  return (
    <LinearGradient
      colors={brand.colors}
      start={brand.start}
      end={brand.end}
      style={style}
      testID={testID}
    >
      {children}
    </LinearGradient>
  );
}
