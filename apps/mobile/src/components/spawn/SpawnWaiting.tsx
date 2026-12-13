import { StyleSheet, View } from 'react-native';

import type { Spawn } from '@/api/types';
import { Loading, Text } from '@/components/ui';
import { STEP_TEXT } from '@/lib/spawn/problems';
import { colors, space } from '@/theme';

/** While the looks and voices are made, or the genial is set up: what is happening, and that
 * leaving is fine (a notification says when it is ready). */
export function SpawnWaiting({ spawn }: { spawn: Spawn }) {
  const setting = spawn.status === 'spawning';
  const step = spawn.step ? STEP_TEXT[spawn.step] : null;
  return (
    <View style={styles.container} accessibilityLiveRegion="polite">
      <Loading />
      <View style={styles.text}>
        <Text variant="heading" style={styles.centered}>
          {setting ? `Setting up ${spawn.name}…` : `Creating ${spawn.name}…`}
        </Text>
        <Text tone="secondary" style={styles.centered}>
          {step ?? 'This takes a moment.'}
        </Text>
        <Text variant="small" tone="secondary" style={styles.centered}>
          You can leave: we’ll tell you when it’s ready.
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.bg.base },
  text: { gap: space.sm, padding: space.xl, alignItems: 'center' },
  centered: { textAlign: 'center' },
});
