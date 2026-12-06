/** Splitting text at its `@handle`s, so each one can be a link. */

export type Segment = { text: string; handle?: string };

const HANDLE = /(^|[^a-z0-9_@])@([a-z0-9_]{3,30})(?![a-z0-9_])/g;

/**
 * The text in order, cut at each `@handle` (handles and usernames are lower case, 3 to
 * 30 letters, digits and underscores). Only the segments with a `handle` are mentions.
 * Joining every `text` gives the original back.
 */
export function splitMentions(text: string): Segment[] {
  const segments: Segment[] = [];
  let from = 0;
  for (const match of text.matchAll(HANDLE)) {
    const start = (match.index ?? 0) + (match[1]?.length ?? 0);
    const handle = match[2] ?? '';
    if (start > from) segments.push({ text: text.slice(from, start) });
    segments.push({ text: `@${handle}`, handle });
    from = start + handle.length + 1;
  }
  if (from < text.length) segments.push({ text: text.slice(from) });
  return segments;
}
