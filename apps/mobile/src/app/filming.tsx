import { StyleSheet } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { useReduceTransparency } from '@/components/Glass';
import { MediaStatusBar } from '@/components/MediaStatusBar';
import { MosaicStage } from '@/components/spawn/MosaicStage';
import { StepLine } from '@/components/spawn/SpawnProgress';
import { Button, Text } from '@/components/ui';

/** Nothing says where a nudge has got to: the line stays where sending it left it. */
const STEPS = ['Sent', 'Filming', 'Posted'] as const;

/** After a nudge is sent: the idea is on its way into the genial's posts. */
export default function FilmingScreen() {
  const { name } = useLocalSearchParams<{ name?: string }>();
  const onLight = useReduceTransparency();
  const main = onLight ? 'primary' : 'onMedia';
  const muted = onLight ? 'secondary' : 'onMediaMuted';
  const who = name ?? 'Your genial';
  return (
    <>
      <MediaStatusBar />
      <MosaicStage>
        <Text variant="title" tone={main} style={styles.centered} accessibilityRole="header">
          Your idea is being filmed…
        </Text>
        <Text tone={muted} style={styles.centered}>
          {who} takes it into account in the next days.
        </Text>
        <StepLine steps={STEPS} at={1} onLight={onLight} />
        <Text variant="small" tone={muted} style={styles.centered}>
          You can leave: it will show up in {who}’s posts.
        </Text>
        <Button title="Done" variant="secondary" onPress={() => router.back()} />
      </MosaicStage>
    </>
  );
}

const styles = StyleSheet.create({
  centered: { textAlign: 'center' },
});
