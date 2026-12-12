import { useInfiniteQuery } from '@tanstack/react-query';

import { selectKind, useAuthStore } from '@/auth/store';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';

/** `GET /me/genials`: the genials this user spawned. Signed-in users only. */
export function useMyGenialsQuery() {
  const isUser = useAuthStore(selectKind) === 'user';
  return useInfiniteQuery({
    queryKey: queryKeys.myGenials,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/me/genials', { params: { query: { cursor: pageParam } } })),
    ...cursorPagination,
    enabled: isUser,
  });
}
