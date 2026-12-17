import { useContext, useEffect, type ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';
import { router, useNavigation } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { LinearGradient } from 'expo-linear-gradient';
import { SafeAreaInsetsContext } from 'react-native-safe-area-context';

import { AiGeneratedChip } from '@/components/brand/AiGeneratedChip';
import { IconButton } from '@/components/ui';
import { colors, radius, space } from '@/theme';

/**
 * The genial full screen, for the moments of the spawn that are about them: what fills the
 * screen (`media`), a way out on top, and what there is to say and do at the bottom, on a
 * scrim dark enough for white text over any picture. The header is put away while it shows.
 */
export function Stage({ media, children }: { media: ReactNode; children: ReactNode }) {
  const navigation = useNavigation();
  useEffect(() => {
    navigation.setOptions({ headerShown: false });
    return () => navigation.setOptions({ headerShown: true });
  }, [navigation]);
  const insets = useContext(SafeAreaInsetsContext);

  return (
    <View style={styles.stage}>
      <StatusBar style="light" />
      {media}
      <View style={[styles.top, { top: (insets?.top ?? 0) + space.xs }]} pointerEvents="box-none">
        <IconButton
          icon="close"
          label="Close"
          color={colors.text.onMedia}
          style={styles.close}
          onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))}
        />
        <AiGeneratedChip variant="media" />
      </View>
      <View style={styles.bottom} pointerEvents="box-none">
        <LinearGradient
          pointerEvents="none"
          colors={[colors.scrimClear, colors.scrim]}
          style={styles.fade}
        />
        <View style={[styles.panel, { paddingBottom: (insets?.bottom ?? 0) + space.lg }]}>
          <View style={styles.column}>{children}</View>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  stage: { flex: 1, backgroundColor: colors.bg.media, overflow: 'hidden' },
  top: {
    position: 'absolute',
    left: space.md,
    right: space.md,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  close: { backgroundColor: colors.mediaChip.bg, borderRadius: radius.md },
  bottom: { position: 'absolute', left: 0, right: 0, bottom: 0 },
  fade: { height: 96 },
  panel: { backgroundColor: colors.scrim, paddingHorizontal: space.lg },
  column: { width: '100%', maxWidth: 560, alignSelf: 'center', gap: space.md },
});
