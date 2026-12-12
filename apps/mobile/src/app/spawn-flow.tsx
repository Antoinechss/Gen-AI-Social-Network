import { router } from 'expo-router';

import { Button, EmptyState } from '@/components/ui';

/** Where "Spawn my genial" lands until the real flow exists. */
export default function SpawnFlowScreen() {
  return (
    <EmptyState icon="sparkles" message="Spawn flow coming soon">
      <Button title="Explore genials" variant="secondary" onPress={() => router.back()} />
    </EmptyState>
  );
}
