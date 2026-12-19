import { useMutation } from '@tanstack/react-query';

import type { VisionResult } from '@/lib/spawn/vision';

/** How long the mock "listens". */
export const VISION_MOCK_MS = 1800;

export const VISION_MOCK: VisionResult = {
  name: 'Mochi',
  age: 24,
  gender: 'woman',
  look: 'A round face, a short blue bob, a yellow raincoat and red boots',
  personality: 'Curious, warm and a bit clumsy; asks everyone about their day',
  voice: 'Bright and quick, with a little laugh',
  story: 'Just moved to the city to open a tiny tea stall by the river',
  city: 'Tokyo, Japan',
};

/**
 * A MOCK: nothing is uploaded, and the answer is always the same. The real call goes here once
 * the contract has the endpoint; the screen needs no other change.
 */
export function useHearVision() {
  return useMutation({
    mutationFn: (_recording: { uri: string }) =>
      new Promise<VisionResult>((resolve) =>
        setTimeout(() => resolve(VISION_MOCK), VISION_MOCK_MS),
      ),
  });
}
