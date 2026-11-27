import { useCallback, useEffect, useRef } from 'react';
import { AppState } from 'react-native';

import { useRecordView } from '@/api/hooks/posts';
import type { Post, ViewSource } from '@/api/types';

import { endViewSession, recordProgress, startViewSession, type ViewSession } from './viewSession';

/**
 * Reports one `POST /posts/{id}/view` per viewing session: a session starts when
 * the post becomes active and ends when it stops being active (scrolled away,
 * screen left), unmounts, or the app goes to the background.
 */
export function useViewTracking({
  post,
  active,
  source,
}: {
  post: Post;
  active: boolean;
  source: ViewSource;
}): { onProgress: (position: number, duration: number) => void } {
  const session = useRef<ViewSession | null>(null);
  const { mutate: recordView } = useRecordView();
  const postId = post.id;
  const mediaType = post.media.type;

  useEffect(() => {
    if (!active) return;

    const start = () => {
      session.current = startViewSession({ postId, source, mediaType, now: Date.now() });
    };
    const end = () => {
      const current = session.current;
      session.current = null;
      if (!current) return;
      const event = endViewSession(current, Date.now());
      if (event.watch_time_ms > 0) recordView({ postId: current.postId, event });
    };

    start();
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'active') {
        if (!session.current) start();
      } else {
        end();
      }
    });
    return () => {
      subscription.remove();
      end();
    };
  }, [active, postId, source, mediaType, recordView]);

  const onProgress = useCallback((position: number, duration: number) => {
    if (session.current) recordProgress(session.current, position, duration);
  }, []);

  return { onProgress };
}
