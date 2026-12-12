import { StyleSheet, useWindowDimensions, View } from 'react-native';

import { Button, Text } from '@/components/ui';
import type { LookCandidate } from '@/lib/spawn/mock';
import { space } from '@/theme';

import { LookImage } from './LookImage';

/** Screen 4: the chosen look, the name, and what happens next. */
export function SpawnDone({
  name,
  look,
  onDone,
}: {
  name: string;
  look: LookCandidate;
  onDone: () => void;
}) {
  const { width } = useWindowDimensions();
  return (
    <View style={styles.container}>
      <LookImage look={look} width={Math.min(width * 0.55, 240)} />
      <Text variant="title" accessibilityRole="header" style={styles.centered}>
        {name}
      </Text>
      <Text style={styles.centered}>Your genial’s intro video is on its way</Text>
      <Button title="Done" onPress={onDone} />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.lg,
    padding: space.xl,
  },
  centered: { textAlign: 'center' },
});
