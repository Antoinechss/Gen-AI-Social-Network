import { useEffect } from 'react';
import { File, Paths } from 'expo-file-system';
import { create } from 'zustand';

/**
 * Which intro videos were watched, kept on this phone only (it colours the ring on the profile
 * picture). By the intro's post: a remade intro is a new post, so its ring is coloured again.
 */
const FILE_NAME = 'genials-watched-intros.v1.json';
const MAX_KEPT = 500;

let file: File | null = null;
const watchedFile = () => (file ??= new File(Paths.document, FILE_NAME));

async function readSaved(): Promise<string[]> {
  try {
    const target = watchedFile();
    if (!target.exists) return [];
    const saved: unknown = JSON.parse(await target.text());
    return Array.isArray(saved) ? saved.filter((id) => typeof id === 'string') : [];
  } catch {
    return [];
  }
}

async function save(ids: string[]): Promise<void> {
  try {
    const target = watchedFile();
    if (!target.exists) target.create();
    await target.write(JSON.stringify(ids));
  } catch {
    // Kept for this session; a ring coloured again is all that can happen.
  }
}

interface Watched {
  /** `null` until read from the phone. */
  ids: string[] | null;
  load: () => Promise<void>;
  mark: (postId: string) => Promise<void>;
}

export const useWatchedIntros = create<Watched>()((set, get) => ({
  ids: null,
  load: async () => {
    if (get().ids) return;
    const saved = await readSaved();
    // Marked while reading: keep those too.
    set((state) => ({ ids: [...new Set([...saved, ...(state.ids ?? [])])] }));
  },
  mark: async (postId) => {
    await get().load();
    const ids = get().ids ?? [];
    if (ids.includes(postId)) return;
    const next = [...ids, postId].slice(-MAX_KEPT);
    set({ ids: next });
    await save(next);
  },
}));

/** Whether this intro has been watched on this phone; `null` until that is known. */
export function useIntroWatched(postId: string): boolean | null {
  const ids = useWatchedIntros((s) => s.ids);
  const load = useWatchedIntros((s) => s.load);
  useEffect(() => void load(), [load]);
  return ids ? ids.includes(postId) : null;
}
