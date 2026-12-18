import { useMutation } from '@tanstack/react-query';

import { api } from '../api';
import { unwrap } from '../errors';

/** `POST /auth/password/forgot`: always 204, whether or not the address has an account. */
export function useForgotPassword() {
  return useMutation({
    mutationFn: (email: string) => unwrap(api.POST('/auth/password/forgot', { body: { email } })),
  });
}

/** `POST /auth/password/reset`: the emailed code and a new password; every session is signed out. */
export function useResetPassword() {
  return useMutation({
    mutationFn: (body: { email: string; code: string; new_password: string }) =>
      unwrap(api.POST('/auth/password/reset', { body })),
  });
}
