import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { GlassSurface } from '@/components/Glass';
import { colors, radius, space } from '@/theme';

import { WaitingMosaic } from './WaitingMosaic';

/** A wait, full screen: the mosaic, and on glass at the bottom what is being waited for. */
export function MosaicStage({ children }: { children: ReactNode }) {
  const insets = useSafeAreaInsets();
  return (
    <View style={styles.container} accessibilityLiveRegion="polite">
      <WaitingMosaic />
      <View style={styles.bottom} pointerEvents="box-none">
        <LinearGradient colors={[colors.scrimClear, colors.scrim]} style={styles.fade} />
        <View style={[styles.shade, { paddingBottom: insets.bottom + space.lg }]}>
          <GlassSurface radius={radius.lg} strength="regular" dark style={styles.panel}>
            {children}
          </GlassSurface>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg.media },
  bottom: { position: 'absolute', left: 0, right: 0, bottom: 0 },
  fade: { height: 48 },
  // White words keep their contrast over any picture (tokens.ts, `scrim`).
  shade: { backgroundColor: colors.scrim, paddingHorizontal: space.lg },
  panel: { alignSelf: 'stretch', gap: space.md, padding: space.lg },
});
