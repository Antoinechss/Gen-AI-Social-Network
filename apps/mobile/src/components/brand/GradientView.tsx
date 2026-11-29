import type { ReactNode } from 'react';
import type { StyleProp, ViewStyle } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';

import { gradient } from '@/theme';

/** The brand gradient (#FFD23F -> #FF4D8D, 135deg). Use sparingly: see apps/mobile/CLAUDE.md. */
export function GradientView({
  style,
  children,
  testID,
}: {
  style?: StyleProp<ViewStyle>;
  children?: ReactNode;
  testID?: string;
}) {
  return (
    <LinearGradient
      colors={gradient.colors}
      start={gradient.start}
      end={gradient.end}
      style={style}
      testID={testID}
    >
      {children}
    </LinearGradient>
  );
}
