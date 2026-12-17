import { useVideoPlayer } from 'expo-video';

import { cachedSource, START_EARLY } from './cache';

/**
 * Starts reading a video that will probably be played next (a genial's intro, from its
 * profile), silent and paused, into the video cache. The player that plays it later finds the
 * start of it on the phone. The player is let go with the screen.
 */
export function useWarmVideo(url: string | undefined): void {
  useVideoPlayer(url ? cachedSource(url) : null, (player) => {
    player.muted = true;
    player.bufferOptions = START_EARLY;
  });
}
