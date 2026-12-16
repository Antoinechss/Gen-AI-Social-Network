import { QueryClient } from '@tanstack/react-query';

import { ApiError, RequestTimeout } from './errors';

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        // Client errors (4xx) won't succeed on retry, and a read that got no answer in fifteen
        // seconds is not tried twice more behind a spinner: the screen says so, with Retry.
        // (Mutations are never retried by themselves: that is TanStack's default, kept.)
        retry: (failureCount, error) =>
          !(error instanceof ApiError && error.status < 500) &&
          !(error instanceof RequestTimeout) &&
          failureCount < 2,
      },
    },
  });
}
