import type { Spawn } from '@/api/types';
import { Button, EmptyState } from '@/components/ui';
import { FAILURE_TEXT } from '@/lib/spawn/problems';

/** A spawn that ended without a genial: it failed (say why), or it expired. */
export function SpawnEnded({ spawn, onStartAgain }: { spawn: Spawn; onStartAgain: () => void }) {
  const message =
    spawn.status === 'expired'
      ? `${spawn.name} wasn’t picked in time, so this spawn expired.`
      : (spawn.failure_reason && FAILURE_TEXT[spawn.failure_reason]) ||
        'We couldn’t make this genial.';
  return (
    <EmptyState icon="glitch" message={message}>
      <Button title="Start again" onPress={onStartAgain} />
    </EmptyState>
  );
}
