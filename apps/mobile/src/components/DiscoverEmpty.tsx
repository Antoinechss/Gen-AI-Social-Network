import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { WaitingMosaic } from '@/components/spawn/WaitingMosaic';
import { Button, Text } from '@/components/ui';
import { space } from '@/theme';

/**
 * A list that has nothing in it yet and fills up with genials: a small mosaic, what is missing,
 * and the way to Explore. Only ever shown in place of content, never over it.
 */
export function DiscoverEmpty({
  message,
  onMedia = false,
  paused = false,
}: {
  message: string;
  onMedia?: boolean;
  /** The screen is out of sight: the mosaic holds still. */
  paused?: boolean;
}) {
  return (
    <View style={styles.container}>
      <View style={styles.mosaic}>
        <WaitingMosaic slow paused={paused} />
      </View>
      <Text variant="heading" tone={onMedia ? 'onMedia' : 'primary'} accessibilityRole="header">
        Discover genials
      </Text>
      <Text tone={onMedia ? 'onMediaMuted' : 'secondary'} style={styles.centered}>
        {message}
      </Text>
      <Button
        title="Explore"
        variant={onMedia ? 'secondary' : 'primary'}
        style={styles.button}
        onPress={() => router.navigate('/explore')}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.md,
    padding: space.xl,
  },
  mosaic: { width: 200, height: 240 },
  centered: { textAlign: 'center' },
  button: { alignSelf: 'stretch' },
});
