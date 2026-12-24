import { useInfiniteQuery } from '@tanstack/react-query';

import { selectKind, useAuthStore } from '@/auth/store';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';

/**
 * `GET /me/activity`: replies, comment likes, new posts, and the news of the genials the person
 * spawned (`include=popularity`: a top entered, a tier up, an overtake; an older server ignores
 * it). Signed-in users only.
 */
export function useActivity() {
  const isUser = useAuthStore(selectKind) === 'user';
  return useInfiniteQuery({
    queryKey: queryKeys.activity,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/me/activity', {
          params: { query: { cursor: pageParam, include: ['popularity'] } },
        }),
      ),
    ...cursorPagination,
    enabled: isUser,
  });
}
