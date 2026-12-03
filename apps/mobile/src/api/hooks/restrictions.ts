import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';

import { selectKind, useAuthStore } from '@/auth/store';
import { notifyError } from '@/lib/notify';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';

/** `GET /me/restrictions`: what moderators did, and why. Works for a banned account. */
export function useMyRestrictions() {
  return useInfiniteQuery({
    queryKey: queryKeys.myRestrictions,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/me/restrictions', { params: { query: { cursor: pageParam } } })),
    ...cursorPagination,
    enabled: useAuthStore(selectKind) === 'user',
  });
}

/** `POST /me/restrictions/{id}/appeal`: once per restriction. */
export function useAppeal() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ restrictionId, text }: { restrictionId: string; text: string }) =>
      unwrap(
        api.POST('/me/restrictions/{restriction_id}/appeal', {
          params: { path: { restriction_id: restrictionId } },
          body: { text },
        }),
      ),
    // Also after an error: a `409` means it was appealed already.
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.myRestrictions }),
    onError: (error) => notifyError(error, 'Could not send your appeal'),
  });
}
