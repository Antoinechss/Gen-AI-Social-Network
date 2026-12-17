import { File, Paths } from 'expo-file-system';

/**
 * A copy of the picked look, for the wait for the clip made from it: the API sends no look
 * while it is making one, and its links work for ten minutes, so without a copy someone who
 * left and came back would wait in front of nothing. It is in the cache folder (the system
 * may empty it: the screen then waits without a picture) and goes when the spawn ends.
 */
const fileOf = (lookId: string) => new File(Paths.cache, `spawn-look-${lookId}.jpg`);

export async function keepLook(lookId: string, url: string): Promise<void> {
  try {
    await File.downloadFileAsync(url, fileOf(lookId), { idempotent: true });
  } catch {
    // No copy: the wait is shown without the picture.
  }
}

export function keptLookUri(lookId: string): string | null {
  try {
    const file = fileOf(lookId);
    return file.exists ? file.uri : null;
  } catch {
    return null;
  }
}

export function forgetLook(lookId: string): void {
  try {
    const file = fileOf(lookId);
    if (file.exists) file.delete();
  } catch {
    // The system clears its cache folder anyway.
  }
}
