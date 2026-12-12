import { router } from 'expo-router';

import { SLOGAN } from '@/lib/brand';

import { Button, EmptyState } from './ui';

export const FEED_EMPTY_MESSAGE = 'The first genials are on their way.';

/**
 * The For You feed with nothing in it: the slogan, one line, and the way to bring the first
 * genial. No placeholder posts.
 */
export function FeedEmpty() {
  return (
    <EmptyState icon="clapperboard" title={SLOGAN} message={FEED_EMPTY_MESSAGE} onMedia>
      <Button
        title="Spawn my genial"
        variant="secondary"
        onPress={() => router.push('/spawn-flow')}
      />
    </EmptyState>
  );
}
