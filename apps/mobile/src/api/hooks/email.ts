import { useMutation, useQueryClient } from '@tanstack/react-query';

import { api } from '../api';
import { ApiError, unwrap } from '../errors';
import { queryKeys } from '../queryKeys';

/** `POST /me/email/code`: a new code to the address. `409` means it is confirmed already. */
export function useSendEmailCode() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      try {
        await unwrap(api.POST('/me/email/code'));
        return 'sent' as const;
      } catch (error) {
        if (error instanceof ApiError && error.code === 'email_already_confirmed') {
          return 'confirmed' as const;
        }
        throw error;
      }
    },
    onSuccess: (result) => {
      if (result === 'confirmed') void queryClient.invalidateQueries({ queryKey: queryKeys.me });
    },
  });
}

/** `POST /me/email/confirm`: the 6-digit code; answers the new `Me`. */
export function useConfirmEmail() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (code: string) => unwrap(api.POST('/me/email/confirm', { body: { code } })),
    onSuccess: (me) => queryClient.setQueryData(queryKeys.me, me),
  });
}
