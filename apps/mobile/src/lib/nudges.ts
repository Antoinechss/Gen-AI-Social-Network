import type { Nudge } from '@/api/types';

/** What My genial says of a nudge whose post isn't out. */
export const NUDGE_WAITING: Record<Nudge['state'], string> = {
  sent: 'Your idea is waiting',
  taken: 'Working on your idea',
  filming: 'Your idea is being filmed',
  posted: 'Your idea was posted',
  dropped: 'This one won’t be filmed',
};
