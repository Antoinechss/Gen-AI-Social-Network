import { StyleSheet, useWindowDimensions, View } from 'react-native';

import { Button, Text } from '@/components/ui';
import { space } from '@/theme';

import { LookImage } from './LookImage';

/** The chosen look, the name, and what happens next. */
export function SpawnDone({
  name,
  lookUri,
  onDone,
}: {
  name: string;
  /** The picked look's picture; null if the API sent none. */
  lookUri: string | null;
  onDone: () => void;
}) {
  const { width } = useWindowDimensions();
  return (
    <View style={styles.container}>
      {lookUri ? (
        <LookImage uri={lookUri} label={name} width={Math.min(width * 0.55, 240)} />
      ) : null}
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
