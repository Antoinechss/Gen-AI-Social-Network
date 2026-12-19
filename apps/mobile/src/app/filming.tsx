import { StyleSheet } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';

import { useNudges } from '@/api/hooks/plans';
import type { Nudge } from '@/api/types';
import { useReduceTransparency } from '@/components/Glass';
import { MediaStatusBar } from '@/components/MediaStatusBar';
import { MosaicStage } from '@/components/spawn/MosaicStage';
import { StepLine } from '@/components/spawn/SpawnProgress';
import { Button, Text } from '@/components/ui';

const STEPS = ['Sent', 'Filming', 'Posted'] as const;

interface Scene {
  title: string;
  line: string;
  /** The step being done; past the last one when all are; none for a nudge that was dropped. */
  at: number | null;
  note: string | null;
}

/** What the screen says of where a nudge is. Without a state (the server doesn't tell yet),
 * the line stays where sending it left it. */
function scene(state: Nudge['state'] | undefined, who: string): Scene {
  const leave = `You can leave: it will show up in ${who}’s posts.`;
  switch (state) {
    case 'sent':
      // Also where it goes back to when the post it was in didn't make it.
      return {
        title: 'Your idea is waiting',
        line: `It’s waiting for ${who}’s next post. That can take a while.`,
        at: 0,
        note: leave,
      };
    case 'taken':
      return {
        title: `${who} is working on your idea…`,
        line: 'The next post is being written around it.',
        at: 1,
        note: leave,
      };
    case 'posted':
      return { title: `${who} posted your idea`, line: 'It’s out now.', at: 3, note: null };
    case 'dropped':
      return {
        title: 'This one won’t be filmed.',
        line: `${who} has been archived.`,
        at: null,
        note: null,
      };
    case 'filming':
      return {
        title: 'Your idea is being filmed…',
        line: 'Its photo or video is being made.',
        at: 1,
        note: leave,
      };
    default:
      return {
        title: 'Your idea is being filmed…',
        line: `${who} takes it into account in the next days.`,
        at: 1,
        note: leave,
      };
  }
}

/** After a nudge is sent, and from My genial until it is posted: where the idea has got to. */
export default function FilmingScreen() {
  const { name, handle, nudgeId } = useLocalSearchParams<{
    name?: string;
    handle?: string;
    nudgeId?: string;
  }>();
  const nudges = useNudges(nudgeId ? (handle ?? '') : '', { follow: nudgeId });
  const nudge = nudges.data?.items.find((item) => item.id === nudgeId);
  const onLight = useReduceTransparency();
  const main = onLight ? 'primary' : 'onMedia';
  const muted = onLight ? 'secondary' : 'onMediaMuted';
  const { title, line, at, note } = scene(nudge?.state, name ?? 'Your genial');
  const postId = nudge?.state === 'posted' ? nudge.post_id : null;
  return (
    <>
      <MediaStatusBar />
      <MosaicStage>
        <Text variant="title" tone={main} style={styles.centered} accessibilityRole="header">
          {title}
        </Text>
        <Text tone={muted} style={styles.centered} accessibilityLiveRegion="polite">
          {line}
        </Text>
        {at === null ? null : <StepLine steps={STEPS} at={at} onLight={onLight} />}
        {note ? (
          <Text variant="small" tone={muted} style={styles.centered}>
            {note}
          </Text>
        ) : null}
        {postId ? (
          <Button
            title="See the post"
            variant="gradient"
            onPress={() => router.replace({ pathname: '/posts/[postId]', params: { postId } })}
          />
        ) : null}
        <Button title="Done" variant="secondary" onPress={() => router.back()} />
      </MosaicStage>
    </>
  );
}

const styles = StyleSheet.create({
  centered: { textAlign: 'center' },
});
