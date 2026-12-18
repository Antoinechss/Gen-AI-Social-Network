import { useState } from 'react';
import { FlatList, StyleSheet, View } from 'react-native';

import { useAppeal, useMyRestrictions } from '@/api/hooks/restrictions';
import { flattenPages } from '@/api/pagination';
import type { Restriction } from '@/api/types';
import { selectKind, useAuthStore } from '@/auth/store';
import { RowsSkeleton } from '@/components/Skeleton';
import { Button, EmptyState, ErrorState, Text, TextField } from '@/components/ui';
import { dateTime } from '@/lib/time';
import { colors, space } from '@/theme';
import { FORM_KEYBOARD } from '@/lib/keyboard';

const WHAT: Record<Restriction['kind'], string> = {
  comment_hidden: 'A comment of yours was removed',
  muted: 'You were muted: you can’t comment',
  banned: 'Your account was banned',
};

const APPEAL: Record<NonNullable<Restriction['appeal']>['status'], string> = {
  open: 'Appeal sent, waiting for a moderator',
  accepted: 'Appeal accepted: this was lifted',
  rejected: 'Appeal reviewed: the decision stands',
};

/** What moderators did to the user's comments or account, why, and their appeals. */
export default function RestrictionsScreen() {
  const restrictions = useMyRestrictions();
  const signedIn = useAuthStore(selectKind) === 'user';
  if (!signedIn) return <EmptyState icon="ticket" message="Sign in to see this." />;
  if (restrictions.isPending) return <RowsSkeleton />;
  if (restrictions.isError && !restrictions.data) {
    return <ErrorState error={restrictions.error} onRetry={() => restrictions.refetch()} />;
  }
  return (
    <FlatList
      data={flattenPages(restrictions.data)}
      keyExtractor={(restriction) => restriction.id}
      {...FORM_KEYBOARD}
      ListEmptyComponent={
        <EmptyState icon="flag" message="No moderator has done anything to your account." />
      }
      onEndReached={() => {
        if (restrictions.hasNextPage && !restrictions.isFetchingNextPage) {
          void restrictions.fetchNextPage();
        }
      }}
      renderItem={({ item }) => <RestrictionRow restriction={item} />}
    />
  );
}

function RestrictionRow({ restriction }: { restriction: Restriction }) {
  const appeal = useAppeal();
  const [writing, setWriting] = useState(false);
  const [text, setText] = useState('');
  // When the screen opened: the server refuses a late appeal anyway.
  const [now] = useState(Date.now);
  const until = restriction.appeal_until;
  const tooLate = until != null && Date.parse(until) < now;
  return (
    <View style={styles.row}>
      <Text variant="bodyStrong">{WHAT[restriction.kind]}</Text>
      <Text variant="small" tone="secondary">
        {dateTime(restriction.created_at)}
        {restriction.ends_at ? ` · until ${dateTime(restriction.ends_at)}` : ''}
      </Text>
      <Text>{restriction.reason}</Text>
      {restriction.appeal ? (
        <Text variant="smallStrong" tone="secondary">
          {APPEAL[restriction.appeal.status]}
        </Text>
      ) : tooLate ? (
        <Text variant="small" tone="secondary">
          The time to appeal ended on {dateTime(until)}, and the comment was erased.
        </Text>
      ) : writing ? (
        <View style={styles.appeal}>
          <TextField
            value={text}
            onChangeText={setText}
            placeholder="Why was this a mistake?"
            accessibilityLabel="Your appeal"
            maxLength={1000}
            multiline
          />
          <View style={styles.buttons}>
            <Button title="Cancel" variant="secondary" onPress={() => setWriting(false)} />
            <Button
              title="Send appeal"
              disabled={appeal.isPending || !text.trim()}
              onPress={() => appeal.mutate({ restrictionId: restriction.id, text: text.trim() })}
            />
          </View>
        </View>
      ) : (
        <>
          {until ? (
            <Text variant="small" tone="secondary">
              You can appeal until {dateTime(until)}.
            </Text>
          ) : null}
          <Button title="Appeal" variant="secondary" onPress={() => setWriting(true)} />
        </>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    padding: space.lg,
    gap: space.sm,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  appeal: { gap: space.sm },
  buttons: { flexDirection: 'row', justifyContent: 'flex-end', gap: space.sm },
});
