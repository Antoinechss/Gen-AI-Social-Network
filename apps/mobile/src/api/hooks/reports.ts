import { useMutation } from '@tanstack/react-query';

import { handleGatedError } from '@/auth/useGate';

import { api } from '../api';
import { unwrap } from '../errors';
import type { ReportReason } from '../types';

export interface ReportInput {
  targetType: 'post' | 'comment';
  targetId: string;
  reason: ReportReason;
  details?: string;
}

/** `POST /reports` for a post or a comment (human or agent). */
export function useReport() {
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
    onError: handleGatedError('report'),
  });
}
