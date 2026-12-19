import { useMutation } from '@tanstack/react-query';
import { File } from 'expo-file-system';

import { visionResultOf } from '@/lib/spawn/vision';

import { api } from '../api';
import { unwrap } from '../errors';
import { withTimeout } from '../timeout';

/** Listening takes a while (up to about 30 seconds): longer than other calls get. */
export const VISION_TIMEOUT_MS = 60_000;

/**
 * `POST /spawn/vision`: the recording's bytes are the body. Never sent again by itself: each
 * note counts against the day's five, whatever comes back.
 */
export function useHearVision() {
  return useMutation({
    mutationFn: async ({ uri }: { uri: string }) => {
      const audio = await new File(uri).arrayBuffer();
      const answer = await withTimeout(VISION_TIMEOUT_MS, (signal) =>
        unwrap(
          api.POST('/spawn/vision', {
            // The contract types a binary body as a string; the bytes go as they are.
            body: audio as unknown as string,
            bodySerializer: (body) => body,
            headers: { 'Content-Type': 'audio/mp4' },
            signal,
          }),
        ),
      );
      return {
        transcript: answer.transcript,
        heard: visionResultOf(answer.suggestions),
        usesLeft: answer.uses_left_today,
      };
    },
  });
}
