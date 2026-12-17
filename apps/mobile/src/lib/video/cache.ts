import { setVideoCacheSizeAsync, type BufferOptions, type VideoSource } from 'expo-video';

/** How much the phone keeps of the videos it has played (the oldest go first). */
export const VIDEO_CACHE_BYTES = 500 * 1024 * 1024;

/**
 * Sets the size of the video cache. expo-video accepts it only while no player exists, and keeps
 * it from one launch to the next, so this runs once as the app starts.
 */
export async function setupVideoCache(): Promise<void> {
  try {
    await setVideoCacheSizeAsync(VIDEO_CACHE_BYTES);
  } catch {
    // A player already exists (a reload while developing): the size set before stays.
  }
}

/**
 * A post's video, kept on the phone once it has been read: seen again, it plays at once and
 * costs no data. Post media links are public and never change, so the link is its own key.
 */
export function cachedSource(url: string): VideoSource {
  return { uri: url, useCaching: true };
}

/**
 * Start as soon as a little is ready, not when the player judges the whole video can play
 * through (iOS), and after 1 s of video instead of 2 s (Android). A slow start is shown to
 * the person (see `useStall`), a stall in the middle is no worse than waiting at the start.
 */
export const START_EARLY: BufferOptions = {
  waitsToMinimizeStalling: false,
  minBufferForPlayback: 1,
};
