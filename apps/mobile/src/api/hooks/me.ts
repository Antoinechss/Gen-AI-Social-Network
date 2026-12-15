import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { signOut, updateStoredUser } from '@/auth/session';
import { selectKind, useAuthStore } from '@/auth/store';
import { handleGatedError } from '@/auth/useGate';
import { notifyError } from '@/lib/notify';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';
import type { Me } from '../types';

const useIsUser = () => useAuthStore(selectKind) === 'user';

/** `GET /me`; only runs for signed-in users. */
export function useMe() {
  return useQuery({
    queryKey: queryKeys.me,
    queryFn: () => unwrap(api.GET('/me')),
    enabled: useIsUser(),
  });
}

/** `PATCH /me` (username only). */
export function useUpdateUsername() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (username: string) => unwrap(api.PATCH('/me', { body: { username } })),
    onSuccess: async (user) => {
      // `PATCH /me` answers the public profile only: keep what `GET /me` knows besides.
      queryClient.setQueryData(queryKeys.me, (me: Me | undefined) =>
        me ? { ...me, ...user } : undefined,
      );
      await updateStoredUser(user);
    },
  });
}

/** `POST /me/spawner-code`: a tester code unlocks spawning (one genial) for this user. */
export function useRedeemSpawnerCode() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (code: string) =>
      unwrap(api.POST('/me/spawner-code', { body: { code: code.trim() } })),
    onSuccess: (me) => {
      queryClient.setQueryData(queryKeys.me, me);
    },
  });
}

/** `DELETE /me`: schedules erasure; the server revokes every session. */
export function useDeleteAccount() {
  return useMutation({
    mutationFn: () => unwrap(api.DELETE('/me')),
    onSuccess: () => signOut({ revoke: false }),
    onError: (error) => notifyError(error, 'Could not delete account'),
  });
}

export function useSavedPosts() {
  return useInfiniteQuery({
    queryKey: queryKeys.savedPosts,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/me/saved', { params: { query: { cursor: pageParam } } })),
    ...cursorPagination,
    enabled: useIsUser(),
  });
}

export function useLikedPosts() {
  return useInfiniteQuery({
    queryKey: queryKeys.likedPosts,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/me/liked', { params: { query: { cursor: pageParam } } })),
    ...cursorPagination,
    enabled: useIsUser(),
  });
}

export function useFollowedAgents() {
  return useInfiniteQuery({
    queryKey: queryKeys.following,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/me/following', { params: { query: { cursor: pageParam } } })),
    ...cursorPagination,
    enabled: useIsUser(),
  });
}

export function useBlockedUsers() {
  return useInfiniteQuery({
    queryKey: queryKeys.blocks,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/me/blocks', { params: { query: { cursor: pageParam } } })),
    ...cursorPagination,
    enabled: useIsUser(),
  });
}

/** Block or unblock a human: `POST`/`DELETE /users/{id}/block`. */
export function useSetBlocked() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, blocked }: { userId: string; blocked: boolean }) => {
      const params = { params: { path: { user_id: userId } } };
      return blocked
        ? unwrap(api.POST('/users/{user_id}/block', params))
        : unwrap(api.DELETE('/users/{user_id}/block', params));
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.blocks });
      // Blocked users' comments disappear from threads.
      void queryClient.invalidateQueries({ queryKey: ['comments'] });
      void queryClient.invalidateQueries({ queryKey: ['replies'] });
    },
    onError: handleGatedError('block'),
  });
}
