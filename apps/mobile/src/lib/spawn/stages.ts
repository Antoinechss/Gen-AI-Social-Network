/** The four stages the waiting screen shows, from the spawn's status and step. */
import type { Spawn } from '@/api/types';

export const STAGES = ['Looks', 'Voice', 'Intro', 'Ready'] as const;

export function stageOf(spawn: Pick<Spawn, 'status' | 'step' | 'chosen_look_id'>): number {
  if (spawn.status === 'spawned') return 3;
  if (spawn.status === 'spawning') return 2;
  // Once a look is picked, or while voices are recorded, the looks are behind.
  return spawn.chosen_look_id || spawn.step === 'making_voices' ? 1 : 0;
}
