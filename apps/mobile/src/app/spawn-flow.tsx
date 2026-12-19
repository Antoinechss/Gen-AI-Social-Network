import { useEffect, useRef, useState } from 'react';
import { router } from 'expo-router';
import { useQueryClient } from '@tanstack/react-query';

import { useMe } from '@/api/hooks/me';
import {
  useChooseLook,
  useChooseSpawn,
  useCreateSpawn,
  useRetryLooks,
  useRetryVoices,
  useSpawn,
} from '@/api/hooks/spawn';
import { ApiError, describeError } from '@/api/errors';
import { queryKeys } from '@/api/queryKeys';
import { selectUser, useAuthStore } from '@/auth/store';
import { useAiConsent } from '@/auth/useAiConsent';
import { ClipScreen } from '@/components/spawn/ClipScreen';
import { ClipWaiting } from '@/components/spawn/ClipWaiting';
import { PickLook } from '@/components/spawn/PickLook';
import { SpawnDone } from '@/components/spawn/SpawnDone';
import { SpawnEnded } from '@/components/spawn/SpawnEnded';
import { SpawnerCodeStep } from '@/components/spawn/SpawnerCodeStep';
import { SpawnForm } from '@/components/spawn/SpawnForm';
import { StepIn } from '@/components/spawn/StepIn';
import { SpawnWaiting } from '@/components/spawn/SpawnWaiting';
import { EmptyState, ErrorState, Loading } from '@/components/ui';
import { uuidv4 } from '@/lib/uuid';
import type { SpawnDraft } from '@/lib/spawn/draft';
import { clearDraft, loadDraft } from '@/lib/spawn/draftStore';
import { clearActiveSpawn, loadActiveSpawn, saveActiveSpawn } from '@/lib/spawn/activeSpawn';
import { forgetLook, keepLook, keptLookUri } from '@/lib/spawn/keptLook';
import { refusalOf } from '@/lib/spawn/problems';
import { askForPushNotifications } from '@/lib/push/register';

/**
 * Spawn a genial, against the real API: the form, then waiting while the looks and voices are
 * made, then the pick, then waiting while the genial is set up, then done. Where the spawn
 * stands is the API's (`GET /spawn/genials/{id}`, read every few seconds while something is
 * being made); the phone only remembers the id, so leaving and coming back carries on.
 *
 * A `clip` spawn (ADR 0051) picks the look alone first; from then on the genial is full screen
 * while its voice is made from that look.
 */
export default function SpawnFlowScreen() {
  const queryClient = useQueryClient();
  const ownerId = useAuthStore(selectUser)?.id;
  const [saved, setSaved] = useState<SpawnDraft | null>(null);
  // The spawn being followed, if any; the phone's own record of it is looked up on opening.
  const [spawnId, setSpawnId] = useState<string | null>(null);
  const [looked, setLooked] = useState(false);
  // Opened signed in: wait for the lookup before showing a form. Signed in from the form
  // (the sign-in sheet): keep the form as it is.
  const [openedSignedIn] = useState(ownerId !== undefined);
  const [formError, setFormError] = useState<string | null>(null);
  const [formRetry, setFormRetry] = useState(false);
  // The server said this person can't spawn (yet): from then on `GET /me` decides the screen.
  const [refused, setRefused] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);
  // The voices' ids when new ones were asked for: if they are the same once the spawn is back
  // to picking, the new voices could not be made.
  const [askedVoices, setAskedVoices] = useState<string[] | null>(null);
  // The look just picked for a clip: the answer to the pick carries no picture of it.
  const [pickedLook, setPickedLook] = useState<{ id: string; uri: string } | null>(null);
  // One key per attempt: sending the same form again after a failed connection reuses it.
  const key = useRef(uuidv4());
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    void loadDraft().then((value) => alive.current && setSaved(value));
    return () => {
      alive.current = false;
    };
  }, []);
  useEffect(() => {
    if (!ownerId) return;
    void loadActiveSpawn(ownerId).then((id) => {
      if (!alive.current) return;
      if (id) setSpawnId((current) => current ?? id);
      setLooked(true);
    });
  }, [ownerId]);

  const me = useMe();
  const spawn = useSpawn(spawnId ?? null);
  const create = useCreateSpawn();
  const consent = useAiConsent();
  const retry = useRetryLooks(spawnId ?? '');
  const retryVoices = useRetryVoices(spawnId ?? '');
  const choose = useChooseSpawn(spawnId ?? '');
  const chooseLook = useChooseLook(spawnId ?? '');
  const status = spawn.data?.status;
  const chosenLookId = spawn.data?.chosen_look_id ?? null;

  // A spawn that ended is no longer "in progress": forget it, but keep showing it until the
  // person moves on.
  useEffect(() => {
    if (status === 'spawned' || status === 'failed' || status === 'expired') {
      void clearActiveSpawn().catch(() => undefined);
      if (chosenLookId) forgetLook(chosenLookId);
      // A failed or expired spawn gives the genial back: `GET /me` knows how many are left.
      void queryClient.invalidateQueries({ queryKey: queryKeys.me });
    }
  }, [status, chosenLookId, queryClient]);
  // The server doesn't know this id (any more): forget it, and start from the form.
  const unknown = spawn.error instanceof ApiError && spawn.error.status === 404;
  useEffect(() => {
    if (unknown) void clearActiveSpawn().catch(() => undefined);
  }, [unknown]);

  const follow = (id: string) => {
    setSpawnId(id);
    if (ownerId) void saveActiveSpawn(ownerId, id).catch(() => undefined);
  };

  const submit = (draft: SpawnDraft) =>
    consent(() => {
      setFormError(null);
      setFormRetry(false);
      create.mutate(
        { draft, key: key.current },
        {
          onSuccess: (made) => {
            follow(made.id);
            // The first moment they would want to know when it is ready.
            void askForPushNotifications().catch(() => undefined);
          },
          onError: (error) => {
            const refusal = refusalOf(error);
            if (refusal.activeSpawnId) {
              follow(refusal.activeSpawnId);
              return;
            }
            // Not a spawner (or no genial left) after all: what `GET /me` says changes the screen.
            if (refusal.needsCode || refusal.limitReached) {
              setRefused(true);
              void queryClient.invalidateQueries({ queryKey: queryKeys.me });
              return;
            }
            setFormError(refusal.message);
            setFormRetry(refusal.retryable);
            // A refused form is another attempt once it is changed; a lost connection isn't.
            if (!refusal.retryable) key.current = uuidv4();
          },
        },
      );
    });

  const startAgain = () => {
    key.current = uuidv4();
    setFormError(null);
    setPickError(null);
    // What was typed before is still on the phone: the form opens with it.
    void loadDraft().then((value) => {
      if (!alive.current) return;
      setSaved(value);
      setSpawnId(null);
    });
  };

  if (saved === null || (openedSignedIn && !looked)) return <Loading />;

  if (spawnId === null || unknown) {
    // Spawning is for testers (ADR 0048): a watcher is asked for the code, and someone who has
    // used their genial is told so. If `GET /me` fails the form is shown: the server decides.
    // Someone who signed in from the form keeps it as it is: the server's answer decides.
    const gated = openedSignedIn || refused;
    if (openedSignedIn && me.isPending) return <Loading />;
    if (gated && me.data && !me.data.is_spawner) {
      return (
        <SpawnerCodeStep
          onUnlocked={() => {
            setRefused(false);
            void loadDraft().then((value) => alive.current && setSaved(value));
          }}
        />
      );
    }
    if (gated && me.data && me.data.spawns_left < 1) {
      return (
        <EmptyState
          icon="glitch"
          message="You’ve already spawned your genial. Your testing slot is used."
        />
      );
    }
    return (
      <StepIn>
        <SpawnForm
          initial={saved}
          onSubmit={submit}
          submitting={create.isPending}
          error={formError}
          canRetry={formRetry}
          onNotSpawner={() => {
            setRefused(true);
            void queryClient.invalidateQueries({ queryKey: queryKeys.me });
          }}
        />
      </StepIn>
    );
  }

  if (spawn.isError && !spawn.data) {
    return <ErrorState error={spawn.error} onRetry={() => void spawn.refetch()} />;
  }
  const current = spawn.data;
  if (!current) return <Loading />;

  // The look of a clip spawn, once picked: from the answer, from the pick, or from the copy.
  const clipLook = current.voice_kind === 'clip' ? current.chosen_look_id : null;
  const clipLookUri = clipLook
    ? (current.looks.find((look) => look.id === clipLook)?.image_url ??
      (pickedLook?.id === clipLook ? pickedLook.uri : keptLookUri(clipLook)))
    : null;

  if (current.status === 'creating' || current.status === 'spawning') {
    const trouble = spawn.isError ? describeError(spawn.error).message : null;
    const reload = () => void spawn.refetch();
    return (
      <StepIn>
        {clipLook ? (
          <ClipWaiting spawn={current} lookUri={clipLookUri} trouble={trouble} onRetry={reload} />
        ) : (
          <SpawnWaiting spawn={current} trouble={trouble} onRetry={reload} />
        )}
      </StepIn>
    );
  }
  if (current.status === 'looks_ready') {
    const busy =
      retry.isPending || retryVoices.isPending || choose.isPending || chooseLook.isPending;
    const unchanged =
      askedVoices !== null &&
      !retryVoices.isPending &&
      askedVoices.length === current.voices.length &&
      askedVoices.every((id, i) => id === current.voices[i]?.id);
    const refused = (e: unknown) => {
      setPickError(refusalOf(e).message);
      // A clip spawn's refusal may mean it moved on (it expired, or the pick was made): read it.
      if (current.voice_kind === 'clip') void spawn.refetch();
    };
    const newVoices = () => {
      setPickError(null);
      setAskedVoices(current.voices.map((voice) => voice.id));
      retryVoices.mutate(undefined, {
        onError: (e) => {
          setAskedVoices(null);
          refused(e);
        },
      });
    };
    const keep = (pick: { look_id: string; voice_id: string }) => {
      setPickError(null);
      setAskedVoices(null);
      choose.mutate(pick, { onError: refused });
    };
    if (clipLook) {
      return (
        <StepIn>
          <ClipScreen
            spawn={current}
            lookUri={clipLookUri}
            busy={busy}
            error={pickError}
            unchanged={unchanged}
            onKeep={(voiceId) => keep({ look_id: clipLook, voice_id: voiceId })}
            onNewVoice={newVoices}
            onReload={() => spawn.refetch()}
          />
        </StepIn>
      );
    }
    return (
      <PickLook
        spawn={current}
        busy={busy}
        error={pickError}
        voicesUnchanged={unchanged}
        onTryAgain={() => {
          setPickError(null);
          setAskedVoices(null);
          retry.mutate(undefined, { onError: (e) => setPickError(refusalOf(e).message) });
        }}
        onNewVoices={newVoices}
        onConfirm={keep}
        onPickLook={(lookId) => {
          setPickError(null);
          const uri = current.looks.find((look) => look.id === lookId)?.image_url;
          if (uri) {
            setPickedLook({ id: lookId, uri });
            void keepLook(lookId, uri);
          }
          chooseLook.mutate(lookId, { onError: refused });
        }}
      />
    );
  }
  if (current.status === 'spawned') {
    const chosen = current.looks.find((look) => look.id === current.chosen_look_id);
    return (
      <SpawnDone
        name={current.name}
        lookUri={chosen?.image_url ?? null}
        onDone={() => {
          // The genial exists now: the draft has done its job, and the tab has a genial.
          void clearDraft().catch(() => undefined);
          void queryClient.invalidateQueries({ queryKey: queryKeys.myGenials });
          router.dismissAll();
        }}
      />
    );
  }
  return <SpawnEnded spawn={current} onStartAgain={startAgain} />;
}
