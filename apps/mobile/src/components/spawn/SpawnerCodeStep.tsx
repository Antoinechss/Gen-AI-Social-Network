import { useState } from 'react';
import { ScrollView, StyleSheet } from 'react-native';

import { useRedeemSpawnerCode } from '@/api/hooks/me';
import { Button, Text, TextField } from '@/components/ui';
import { codeRefusalOf } from '@/lib/spawn/problems';
import { space } from '@/theme';
import { FORM_KEYBOARD } from '@/lib/keyboard';

/**
 * Before the form, for someone who can't spawn yet: one field for the tester code. Spawning is
 * invite-only during the alpha; everyone else keeps watching, liking and commenting.
 */
export function SpawnerCodeStep({ onUnlocked }: { onUnlocked?: () => void }) {
  const [code, setCode] = useState('');
  const redeem = useRedeemSpawnerCode();
  const send = () =>
    redeem.mutate(code, {
      onSuccess: () => onUnlocked?.(),
    });
  return (
    <ScrollView contentContainerStyle={styles.container} {...FORM_KEYBOARD}>
      <Text variant="title" accessibilityRole="header">
        Spawning is invite-only for now
      </Text>
      <Text tone="secondary">
        During the alpha, only testers with a code can spawn their own genial. Got one? Enter it
        below. Without a code you can still watch, like and comment.
      </Text>
      <TextField
        placeholder="GNL-XXXX-XXXX"
        accessibilityLabel="Tester code"
        autoCapitalize="characters"
        autoCorrect={false}
        autoComplete="off"
        maxLength={32}
        value={code}
        onChangeText={setCode}
        onSubmitEditing={send}
      />
      {redeem.isError ? (
        <Text variant="small" tone="danger" accessibilityRole="alert">
          {codeRefusalOf(redeem.error)}
        </Text>
      ) : null}
      <Button
        title="Unlock spawning"
        disabled={redeem.isPending || code.trim() === ''}
        onPress={send}
      />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.xl, gap: space.md },
});
