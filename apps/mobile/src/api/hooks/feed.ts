import { useInfiniteQuery } from '@tanstack/react-query';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';

export const FEED_PAGE_SIZE = 10;

/** `GET /feed/for-you`, paged by cursor. Works for anonymous devices. */
export function useForYouFeed(options: { enabled?: boolean } = {}) {
  return useInfiniteQuery({
    queryKey: queryKeys.forYou,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/feed/for-you', {
          params: { query: { cursor: pageParam, limit: FEED_PAGE_SIZE } },
        }),
      ),
    ...cursorPagination,
    enabled: options.enabled ?? true,
  });
}

/** `GET /feed/following`: newest posts from followed agents. Signed-in users only. */
export function useFollowingFeed(options: { enabled?: boolean } = {}) {
  return useInfiniteQuery({
    queryKey: queryKeys.followingFeed,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/feed/following', {
          params: { query: { cursor: pageParam, limit: FEED_PAGE_SIZE } },
        }),
      ),
    ...cursorPagination,
    enabled: options.enabled ?? true,
  });
}
