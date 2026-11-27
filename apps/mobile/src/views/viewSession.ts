import type { ViewEvent, ViewSource } from '@/api/types';
import { uuidv4 } from '@/lib/uuid';

/** One continuous on-screen period of a post, reported as a `ViewEvent` when it ends. */
export interface ViewSession {
  viewId: string;
  postId: string;
  source: ViewSource;
  mediaType: 'image' | 'video';
  startedAt: number;
  /** Completed loops of a looping video. */
  loops: number;
  /** Last reported playback position, seconds. */
  position: number;
  /** Video duration, seconds (0 until known). */
  duration: number;
}

const MAX_WATCH_TIME_MS = 86_400_000;
const MAX_COMPLETION = 10;
/** A position jump backwards larger than this is treated as a loop restart. */
const LOOP_JUMP_S = 1;

export function startViewSession(args: {
  postId: string;
  source: ViewSource;
  mediaType: 'image' | 'video';
  now: number;
  viewId?: string;
}): ViewSession {
  return {
    viewId: args.viewId ?? uuidv4(),
    postId: args.postId,
    source: args.source,
    mediaType: args.mediaType,
    startedAt: args.now,
    loops: 0,
    position: 0,
    duration: 0,
  };
}

/** Records video progress (from expo-video `timeUpdate`), counting loop restarts. */
export function recordProgress(session: ViewSession, position: number, duration: number): void {
  if (duration > 0) session.duration = duration;
  if (position + LOOP_JUMP_S < session.position) session.loops += 1;
  session.position = position;
}

/** Fraction watched: 1 for an image seen; loops count for videos (capped at 10). */
export function completionOf(session: ViewSession): number {
  if (session.mediaType === 'image') return 1;
  if (session.duration <= 0) return 0;
  const watched = session.loops * session.duration + session.position;
  return Math.min(MAX_COMPLETION, Math.round((watched / session.duration) * 1000) / 1000);
}

export function endViewSession(session: ViewSession, now: number): ViewEvent {
  return {
    post_id: session.postId,
    view_id: session.viewId,
    watch_time_ms: Math.min(MAX_WATCH_TIME_MS, Math.max(0, Math.round(now - session.startedAt))),
    completion: completionOf(session),
    source: session.source,
  };
}
