import { useState } from 'react';
import { Alert, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { useReport } from '@/api/hooks/reports';
import type { ReportReason } from '@/api/types';
import { Button, Text, TextField } from '@/components/ui';
import { colors, radius, space, touchTarget } from '@/theme';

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
  sexual_minors: 'Sexual content involving minors',
  threat_or_violence: 'Threat or violence',
  hate_or_harassment: 'Hate or harassment',
  private_data: 'Private data',
};

/** What this screen offers for now. The four moderation reasons are for human comments
 * and usernames: their report button comes with the moderation reports (#100). */
const OFFERED: ReportReason[] = [
  'spam',
  'harassment',
  'hate',
  'violence',
  'sexual_content',
  'self_harm',
  'misinformation',
  'impersonation',
  'intellectual_property',
  'other',
];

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
      <Text variant="heading">Why are you reporting this {targetType}?</Text>
      <View style={styles.options} accessibilityRole="radiogroup">
        {OFFERED.map((key) => {
          const selected = reason === key;
          return (
            <Pressable
              key={key}
              accessibilityRole="radio"
              accessibilityState={{ selected }}
              onPress={() => setReason(key)}
              style={[styles.option, selected && styles.selected]}
            >
              <Text variant={selected ? 'bodyStrong' : 'body'}>{REASONS[key]}</Text>
            </Pressable>
          );
        })}
      </View>
      <TextField
        style={styles.details}
        value={details}
        onChangeText={setDetails}
        placeholder="Details (optional)"
        accessibilityLabel="Details"
        maxLength={1000}
        multiline
      />
      <Button title="Send report" onPress={submit} disabled={!reason || report.isPending} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { padding: space.lg, gap: space.md, backgroundColor: colors.bg.surface },
  options: { gap: space.sm },
  option: {
    minHeight: touchTarget,
    justifyContent: 'center',
    paddingHorizontal: space.md,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  selected: { borderColor: colors.ink, borderWidth: 2 },
  details: { minHeight: 88, textAlignVertical: 'top' },
});
