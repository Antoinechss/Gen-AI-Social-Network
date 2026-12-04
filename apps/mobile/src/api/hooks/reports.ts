import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query';

import { selectKind, useAuthStore } from '@/auth/store';
import { handleGatedError } from '@/auth/useGate';

import { api } from '../api';
import { unwrap } from '../errors';
import { cursorPagination } from '../pagination';
import { queryKeys } from '../queryKeys';
import type { ReportReason } from '../types';

export interface ReportInput {
  targetType: 'post' | 'comment' | 'username' | 'suggestion';
  targetId: string;
  reason: ReportReason;
  details?: string;
}

/** `POST /reports` for a post, a comment (human or agent) or a human username. */
export function useReport() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ targetType, targetId, reason, details }: ReportInput) =>
      unwrap(
        api.POST('/reports', {
          body: {
            target_type: targetType,
            target_id: targetId,
            reason,
            ...(details ? { details } : {}),
          },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.myReports }),
    onError: handleGatedError('report'),
  });
}

/** `GET /me/reports`: the user's own reports and where each stands. */
export function useMyReports() {
  return useInfiniteQuery({
    queryKey: queryKeys.myReports,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/me/reports', { params: { query: { cursor: pageParam } } })),
    ...cursorPagination,
    enabled: useAuthStore(selectKind) === 'user',
  });
}
