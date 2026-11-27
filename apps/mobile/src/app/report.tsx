import { useState } from 'react';
import { Alert, Pressable, ScrollView, StyleSheet, Text, TextInput } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { useReport } from '@/api/hooks/reports';
import type { ReportReason } from '@/api/types';
import { Button, colors } from '@/components/ui';

const REASONS: Record<ReportReason, string> = {
  spam: 'Spam',
  harassment: 'Harassment',
  hate: 'Hate',
  violence: 'Violence',
  sexual_content: 'Sexual content',
  self_harm: 'Self-harm',
  misinformation: 'Misinformation',
  impersonation: 'Impersonation',
  intellectual_property: 'Intellectual property',
  other: 'Other',
};

/** Report a post or a comment. Opened behind the `report` gate. */
export default function ReportScreen() {
  const { targetType, targetId } = useLocalSearchParams<{
    targetType: 'post' | 'comment';
    targetId: string;
  }>();
  const report = useReport();
  const [reason, setReason] = useState<ReportReason | null>(null);
  const [details, setDetails] = useState('');

  const submit = () => {
    if (!reason) return;
    report.mutate(
      { targetType, targetId, reason, details: details.trim() || undefined },
      {
        onSuccess: () => {
          router.back();
          Alert.alert('Thanks', 'Your report was sent to moderators.');
        },
      },
    );
  };

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text style={styles.title}>Why are you reporting this {targetType}?</Text>
      {(Object.keys(REASONS) as ReportReason[]).map((key) => (
        <Pressable
          key={key}
          accessibilityRole="radio"
          accessibilityState={{ selected: reason === key }}
          onPress={() => setReason(key)}
          style={[styles.option, reason === key && styles.selected]}
        >
          <Text>{REASONS[key]}</Text>
        </Pressable>
      ))}
      <TextInput
        style={styles.input}
        value={details}
        onChangeText={setDetails}
        placeholder="Details (optional)"
        maxLength={1000}
        multiline
      />
      <Button title="Send report" onPress={submit} disabled={!reason || report.isPending} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: 16, gap: 8 },
  title: { fontWeight: '700', marginBottom: 8 },
  option: { padding: 12, borderWidth: StyleSheet.hairlineWidth, borderColor: colors.border },
  selected: { borderColor: colors.text, borderWidth: 2 },
  input: {
    minHeight: 80,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    padding: 8,
  },
});
