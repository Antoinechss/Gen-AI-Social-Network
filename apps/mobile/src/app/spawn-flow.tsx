import { useCallback, useEffect, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { router } from 'expo-router';

import { selectUser, useAuthStore } from '@/auth/store';
import { PickLook } from '@/components/spawn/PickLook';
import { SpawnDone } from '@/components/spawn/SpawnDone';
import { SpawnForm } from '@/components/spawn/SpawnForm';
import { Centered, ErrorState, Loading, Text } from '@/components/ui';
import type { SpawnDraft } from '@/lib/spawn/draft';
import { clearDraft, loadDraft } from '@/lib/spawn/draftStore';
import { newGenial, useMyGenials } from '@/lib/spawn/myGenials';
import {
  CREATE_DELAY_MS,
  RETRY_DELAY_MS,
  generateLooks,
  type LookCandidate,
} from '@/lib/spawn/mock';
import { colors } from '@/theme';

type Step = 'form' | 'creating' | 'pick' | 'done';

/**
 * Spawn my genial: form, waiting, pick a look, done. All of it runs on mock data until the
 * backend exists (src/lib/spawn/mock.ts); nothing is sent anywhere.
 */
export default function SpawnFlowScreen() {
  const [step, setStep] = useState<Step>('form');
  const [draft, setDraft] = useState<SpawnDraft | null>(null);
  const [saved, setSaved] = useState<SpawnDraft | null>(null);
  const [candidates, setCandidates] = useState<LookCandidate[]>([]);
  const [tries, setTries] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const alive = useRef(true);
  const ownerId = useAuthStore(selectUser)?.id;
  const addGenial = useMyGenials((s) => s.add);
  useEffect(() => {
    alive.current = true;
    void loadDraft().then((value) => {
      if (alive.current) setSaved(value);
    });
    return () => {
      alive.current = false;
    };
  }, []);

  const generate = useCallback(async (from: SpawnDraft, attempt: number, delayMs: number) => {
    setBusy(true);
    setFailed(false);
    try {
      const looks = await generateLooks(from, attempt, delayMs);
      if (!alive.current) return;
      setCandidates(looks);
      setSelected(null);
      setTries(attempt);
      setStep('pick');
    } catch {
      if (alive.current) setFailed(true);
    } finally {
      if (alive.current) setBusy(false);
    }
  }, []);

  const create = (value: SpawnDraft) => {
    setDraft(value);
    setStep('creating');
    void generate(value, 1, CREATE_DELAY_MS);
  };

  if (step === 'form') {
    if (!saved) return <Loading />;
    return <SpawnForm initial={saved} onSubmit={create} />;
  }

  if (step === 'creating') {
    if (failed && draft) {
      return (
        <ErrorState
          error={new Error('Something went wrong')}
          onRetry={() => void generate(draft, 1, CREATE_DELAY_MS)}
        />
      );
    }
    return (
      <View style={styles.waiting} accessibilityLiveRegion="polite">
        <Loading />
        <Centered>
          <Text variant="heading">Creating your genial…</Text>
          <Text tone="secondary">This takes a moment.</Text>
        </Centered>
      </View>
    );
  }

  const look = candidates.find((c) => c.id === selected);
  if (step === 'done' && draft && look) {
    return <SpawnDone name={draft.name.trim()} look={look} onDone={() => router.dismissAll()} />;
  }

  if (!draft) return null;
  return (
    <PickLook
      name={draft.name.trim()}
      candidates={candidates}
      selected={selected}
      onSelect={setSelected}
      tries={tries}
      busy={busy}
      onTryAgain={() => void generate(draft, tries + 1, RETRY_DELAY_MS)}
      onConfirm={() => {
        // The genial exists now: the draft has done its job.
        void clearDraft().catch(() => undefined);
        // Mock backend: in development the genial shows in the tab, from the phone's own list.
        if (__DEV__ && ownerId) void addGenial(newGenial(ownerId, draft));
        setStep('done');
      }}
    />
  );
}

const styles = StyleSheet.create({
  waiting: { flex: 1, backgroundColor: colors.bg.base },
});
