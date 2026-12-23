import { Alert, StyleSheet, View } from 'react-native';

import { useDeleteGenial, usePauseGenial } from '@/api/hooks/genials';
import { Icon } from '@/components/icons/Icon';
import { Button, ListRow, Text } from '@/components/ui';
import type { MyGenial } from '@/lib/spawn/myGenials';
import { notifyError } from '@/lib/notify';
import { colors, radius, space } from '@/theme';

/** What My genial says while it is paused. */
export const PAUSED_NOTE = 'Paused: posts nothing until you resume it.';

/** Whether deleting it loses Sparks: it has a plan or extras ordered. */
function spentOn(genial: MyGenial): boolean {
  const a = genial.allowance;
  return !!a && (!!a.plan || a.extra_photos > 0 || a.extra_videos > 0);
}

/**
 * The notice at the top of a paused genial's page, with the way to resume it. Only its owner
 * sees that it is paused: its public profile doesn't change.
 */
export function PausedNotice({ genial }: { genial: MyGenial }) {
  const pause = usePauseGenial(genial.id);
  if (!genial.paused) return null;
  return (
    <View testID="paused-notice" style={styles.notice}>
      <Icon name="pause" size={20} color={colors.text.primary} />
      <Text style={styles.noticeText}>{PAUSED_NOTE}</Text>
      <Button
        title="Resume"
        variant="secondary"
        disabled={pause.isPending}
        onPress={() =>
          pause.mutate(false, { onError: (e) => notifyError(e, `Could not resume ${genial.name}`) })
        }
      />
    </View>
  );
}

/**
 * Pause or resume it (a public genial only), and delete it for good, after a confirmation that
 * names it. Nothing from a server that doesn't offer them yet.
 */
export function GenialControls({ genial }: { genial: MyGenial }) {
  const pause = usePauseGenial(genial.id);
  const remove = useDeleteGenial(genial.id);
  if (genial.paused === null) return null;

  const setPaused = (paused: boolean) =>
    pause.mutate(paused, {
      onError: (e) =>
        notifyError(
          e,
          paused ? `Could not pause ${genial.name}` : `Could not resume ${genial.name}`,
        ),
    });

  const confirmDelete = () =>
    Alert.alert(
      `Delete ${genial.name} for good?`,
      [
        'Its posts, comments and memories are erased, and its name can’t be used again.',
        spentOn(genial) ? 'Sparks spent on it aren’t refunded.' : null,
        'This can’t be undone.',
      ]
        .filter(Boolean)
        .join(' '),
      [
        { text: 'Cancel', style: 'cancel', isPreferred: true },
        {
          text: 'Delete',
          style: 'destructive',
          onPress: () =>
            remove.mutate(undefined, {
              onError: (e) => notifyError(e, `Could not delete ${genial.name}`),
            }),
        },
      ],
    );

  const busy = pause.isPending || remove.isPending;
  return (
    <View testID="genial-controls" style={styles.section}>
      <Text variant="heading" accessibilityRole="header">
        Manage {genial.name}
      </Text>
      {/* Only a public genial posts, so only a public genial can be paused. */}
      {genial.live ? (
        genial.paused ? (
          <ListRow
            title="Resume"
            subtitle={PAUSED_NOTE}
            left={<Icon name="play" size={20} color={colors.text.primary} />}
            onPress={busy ? undefined : () => setPaused(false)}
          />
        ) : (
          <ListRow
            title="Pause"
            subtitle="Stops posting and replying. Your plan keeps running while paused."
            left={<Icon name="pause" size={20} color={colors.text.primary} />}
            onPress={busy ? undefined : () => setPaused(true)}
          />
        )
      ) : null}
      <Button
        title={`Delete ${genial.name}`}
        variant="danger"
        disabled={busy}
        onPress={confirmDelete}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: space.sm },
  notice: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    padding: space.md,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: colors.border,
    backgroundColor: colors.bg.surface,
  },
  noticeText: { flex: 1 },
});
