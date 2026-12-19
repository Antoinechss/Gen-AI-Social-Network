import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { WaitingMosaic } from '@/components/spawn/WaitingMosaic';
import { colors, radius, space } from '@/theme';

/**
 * The waiting screens' mosaic, slow and dimmed, behind a first-launch or account form. The
 * form goes in a `FormPanel`, where its words keep their contrast over any picture.
 */
export function MosaicBackdrop({ children }: { children: ReactNode }) {
  return (
    <View style={styles.screen}>
      <WaitingMosaic slow />
      <View pointerEvents="none" style={[StyleSheet.absoluteFill, styles.veil]} />
      {children}
    </View>
  );
}

/** The nearly solid panel a form sits on. `roomy`: wider gaps between its parts. */
export function FormPanel({ children, roomy }: { children: ReactNode; roomy?: boolean }) {
  return <View style={[styles.panel, roomy && styles.roomy]}>{children}</View>;
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg.base },
  veil: { backgroundColor: colors.bg.veil },
  panel: {
    gap: space.md,
    padding: space.lg,
    borderRadius: radius.lg,
    backgroundColor: colors.bg.panel,
  },
  roomy: { gap: space.xl },
});
