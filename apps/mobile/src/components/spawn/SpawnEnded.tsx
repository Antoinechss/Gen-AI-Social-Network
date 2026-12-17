import type { Spawn } from '@/api/types';
import { Button, EmptyState, Text } from '@/components/ui';
import { FAILURE_TEXT } from '@/lib/spawn/problems';

/** Why this spawn ended without a genial. */
function endingOf(spawn: Spawn): string {
  if (spawn.status === 'expired') {
    return `${spawn.name} wasn’t picked in time, so this spawn expired.`;
  }
  // A clip spawn that failed between its look and its voice: no clip could be made, or none
  // of them could be kept (ADR 0051).
  if (
    spawn.voice_kind === 'clip' &&
    spawn.chosen_look_id &&
    !spawn.chosen_voice_id &&
    spawn.failure_reason === 'provider_error'
  ) {
    return `We couldn’t get a voice for ${spawn.name} that could be kept.`;
  }
  return (
    (spawn.failure_reason && FAILURE_TEXT[spawn.failure_reason]) || 'We couldn’t make this genial.'
  );
}

/** A spawn that ended without a genial: it failed (say why), or it expired. */
export function SpawnEnded({ spawn, onStartAgain }: { spawn: Spawn; onStartAgain: () => void }) {
  // A refunded or released ticket doesn't count: they can spawn again.
  const unused = spawn.ticket === 'refunded' || spawn.ticket === 'released';
  return (
    <EmptyState icon="glitch" message={endingOf(spawn)}>
      {unused ? (
        <Text variant="small" tone="secondary">
          Your spawn wasn’t used.
        </Text>
      ) : null}
      <Button title="Start again" onPress={onStartAgain} />
    </EmptyState>
  );
}
