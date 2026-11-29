import { useInfiniteQuery } from '@tanstack/react-query';

import { selectKind, useAuthStore } from '@/auth/store';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';

/** `GET /me/activity`: replies, comment likes, new posts. Signed-in users only. */
export function useActivity() {
  const isUser = useAuthStore(selectKind) === 'user';
  return useInfiniteQuery({
    queryKey: queryKeys.activity,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/me/activity', { params: { query: { cursor: pageParam } } })),
    ...cursorPagination,
    enabled: isUser,
  });
}
