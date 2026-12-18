import { useState } from 'react';
import { Alert, ScrollView, StyleSheet, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { useReport } from '@/api/hooks/reports';
import type { ReportReason } from '@/api/types';
import { Button, Text, TextField, Tap } from '@/components/ui';
import { colors, radius, space, touchTarget } from '@/theme';
import { FORM_KEYBOARD } from '@/lib/keyboard';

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

/** Posts and agents' comments: these. */
const GENERAL: ReportReason[] = [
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

/** Human comments and usernames: the four moderation reasons. */
const HUMAN: ReportReason[] = [
  'sexual_minors',
  'threat_or_violence',
  'hate_or_harassment',
  'private_data',
];

/** Report a post, a comment, or a username. Opened behind the `report` gate. */
export default function ReportScreen() {
  const { targetType, targetId, human } = useLocalSearchParams<{
    targetType: 'post' | 'comment' | 'username';
    targetId: string;
    /** "1" for a human's comment or username. */
    human?: string;
  }>();
  const offered = targetType === 'username' || human === '1' ? HUMAN : GENERAL;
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
          Alert.alert(
            'Thanks',
            'Your report was sent. You can see what comes of it under My account, My reports.',
          );
        },
      },
    );
  };

  return (
    <ScrollView contentContainerStyle={styles.container} {...FORM_KEYBOARD}>
      <Text variant="heading">
        Why are you reporting this {targetType === 'username' ? 'username' : targetType}?
      </Text>
      <View style={styles.options} accessibilityRole="radiogroup">
        {offered.map((key) => {
          const selected = reason === key;
          return (
            <Tap
              key={key}
              accessibilityRole="radio"
              accessibilityState={{ selected }}
              onPress={() => setReason(key)}
              style={[styles.option, selected && styles.selected]}
            >
              <Text variant={selected ? 'bodyStrong' : 'body'}>{REASONS[key]}</Text>
            </Tap>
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
