import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { useNudge, useNudges, useOrderExtra, useSparks } from '@/api/hooks/plans';
import { ApiError, errorMessage } from '@/api/errors';
import type { GenialAllowance } from '@/api/types';
import { Icon } from '@/components/icons/Icon';
import { Button, ListRow, Text, TextField } from '@/components/ui';
import { useAiConsent } from '@/auth/useAiConsent';
import { useGate } from '@/auth/useGate';
import { useAttemptKey } from '@/lib/attemptKey';
import { NUDGE_WAITING } from '@/lib/nudges';
import { DEMO_NOTE, PLANS, SPARK_COSTS } from '@/lib/plans';
import type { MyGenial } from '@/lib/spawn/myGenials';
import { colors, radius, space } from '@/theme';

const COST = Object.fromEntries(SPARK_COSTS.map((c) => [c.what, c.sparks])) as Record<
  'Nudge' | 'Photo' | 'Video',
  number
>;
const MAX_NUDGE = 200;

const count = (n: number, what: string) => `${n} ${what}${n === 1 ? '' : 's'}`;

/** "12 Jan". */
const shortDate = (iso: string) =>
  new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });

/** "6 photos and 3 videos". */
function left(a: GenialAllowance): string {
  return `${count(a.photos_left, 'photo')} and ${count(a.videos_left, 'video')}`;
}

/** The plan, the Sparks, a nudge and an extra photo or video, for one genial of yours. */
export function GenialPerks({
  genial,
  allowance,
}: {
  genial: MyGenial;
  allowance: GenialAllowance;
}) {
  const gate = useGate();
  const consent = useAiConsent();
  const sparks = useSparks();
  const balance = sparks.data?.balance;
  const granted = sparks.data?.purchases_enabled === false;
  const [message, setMessage] = useState<string | null>(null);
  const [needMore, setNeedMore] = useState(false);
  const [writing, setWriting] = useState(false);
  const [text, setText] = useState('');

  const order = useOrderExtra(genial.id);
  const nudge = useNudge(genial.id);
  const extraKey = useAttemptKey();
  const nudgeKey = useAttemptKey();

  const fail = (error: unknown) => {
    setNeedMore(error instanceof ApiError && error.code === 'not_enough_sparks');
    setMessage(errorMessage(error));
  };

  const orderExtra = (kind: 'photo' | 'video') =>
    gate('buy', () => {
      setMessage(null);
      setNeedMore(false);
      order.mutate(
        { kind, key: extraKey.key() },
        {
          onSuccess: () => {
            extraKey.settle();
            setMessage(`A ${kind} is on its way: ${genial.name} posts it within a day.`);
          },
          onError: (error) => {
            extraKey.settle(error);
            fail(error);
          },
        },
      );
    });

  // The latest nudge stays in sight until its post is out: it can take days.
  const latest = useNudges(genial.live ? genial.id : '').data?.items?.[0];
  const waiting = latest && latest.state !== 'posted' ? latest : null;
  const openNudge = (nudgeId?: string) =>
    router.push({
      pathname: '/filming',
      params: { name: genial.name, ...(nudgeId ? { handle: genial.id, nudgeId } : {}) },
    });

  const sendNudge = () =>
    gate('buy', () =>
      consent(() => {
        setMessage(null);
        setNeedMore(false);
        nudge.mutate(
          { text: text.trim(), key: nudgeKey.key() },
          {
            onSuccess: ({ nudge: sent }) => {
              nudgeKey.settle();
              setText('');
              setWriting(false);
              setMessage(`Nudge sent. ${genial.name} will take it into account in the next days.`);
              openNudge(sent?.id);
            },
            onError: (error) => {
              nudgeKey.settle(error);
              fail(error);
            },
          },
        );
      }),
    );

  const plan = allowance.plan;
  const planName = PLANS.find((p) => p.key === plan?.name)?.name;
  const busy = order.isPending || nudge.isPending;
  const extras = [
    allowance.extra_photos > 0 ? count(allowance.extra_photos, 'photo') : null,
    allowance.extra_videos > 0 ? count(allowance.extra_videos, 'video') : null,
  ].filter((x) => x !== null);

  return (
    <>
      <View style={styles.section}>
        <Text variant="heading" accessibilityRole="header">
          Plan
        </Text>
        {plan ? (
          <Text>
            {planName}, until {shortDate(plan.valid_until)}.
          </Text>
        ) : (
          <Text tone="secondary">
            {genial.live
              ? granted
                ? 'No plan yet. The team grants plans during the alpha.'
                : 'No plan yet: pick one to keep it posting.'
              : 'Its plan can start once its intro is approved.'}
          </Text>
        )}
        {allowance.ticket ? (
          <Text tone="secondary">
            Ticket: {count(allowance.ticket.photos_per_week, 'photo')} a week until{' '}
            {shortDate(allowance.ticket.valid_until)}.
          </Text>
        ) : null}
        {genial.live ? <Text tone="secondary">Left this week: {left(allowance)}.</Text> : null}
        {extras.length > 0 ? (
          <Text tone="secondary">Extra posts on their way: {extras.join(' and ')}.</Text>
        ) : null}
      </View>

      <View style={styles.sparks}>
        <Icon name="spark" size={18} color={colors.text.primary} />
        <Text variant="bodyStrong" accessibilityLabel={`Sparks: ${balance ?? 0}`}>
          {balance ?? 0} Sparks
        </Text>
      </View>

      {genial.live ? (
        <>
          {waiting ? (
            <View style={styles.waiting}>
              <ListRow
                title={NUDGE_WAITING[waiting.state]}
                subtitle={waiting.text}
                left={<Icon name="spark" size={20} color={colors.text.primary} />}
                onPress={() => openNudge(waiting.id)}
              />
            </View>
          ) : null}
          {writing ? (
            <View style={styles.section}>
              <TextField
                value={text}
                onChangeText={setText}
                placeholder="What could happen to it? Something small."
                accessibilityLabel="Nudge"
                maxLength={MAX_NUDGE}
                multiline
              />
              <Button
                title={`Send for ${COST.Nudge} Sparks`}
                icon="spark"
                disabled={busy || text.trim() === ''}
                onPress={sendNudge}
              />
              <Button title="Cancel" variant="secondary" onPress={() => setWriting(false)} />
            </View>
          ) : (
            <Button
              title="Nudge"
              icon="spark"
              accessibilityLabel={`Nudge, ${COST.Nudge} Sparks`}
              onPress={() => setWriting(true)}
            />
          )}
          <View style={styles.extras}>
            <Button
              title={`Extra photo · ${COST.Photo}`}
              variant="secondary"
              icon="spark"
              style={styles.extra}
              disabled={busy}
              accessibilityLabel={`Extra photo, ${COST.Photo} Sparks`}
              onPress={() => orderExtra('photo')}
            />
            <Button
              title={`Extra video · ${COST.Video}`}
              variant="secondary"
              icon="spark"
              style={styles.extra}
              disabled={busy}
              accessibilityLabel={`Extra video, ${COST.Video} Sparks`}
              onPress={() => orderExtra('video')}
            />
          </View>
        </>
      ) : (
        <Text tone="secondary">
          Nudges and extra posts open once {genial.name}&apos;s intro is approved.
        </Text>
      )}

      {message ? (
        <Text accessibilityRole="alert" accessibilityLiveRegion="polite">
          {message}
        </Text>
      ) : null}
      {needMore && !granted ? (
        <Button
          title="Get Sparks"
          variant="secondary"
          onPress={() => router.push({ pathname: '/plans', params: { handle: genial.id } })}
        />
      ) : null}
      <Text variant="small" tone="secondary">
        {granted
          ? 'Sparks and plans are granted by the team during the alpha.'
          : `${DEMO_NOTE}: Sparks are free for now.`}
      </Text>
    </>
  );
}

const styles = StyleSheet.create({
  section: { gap: space.sm },
  waiting: {
    borderRadius: radius.md,
    overflow: 'hidden',
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
  },
  sparks: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  extras: { flexDirection: 'row', gap: space.sm },
  extra: { flex: 1 },
});
