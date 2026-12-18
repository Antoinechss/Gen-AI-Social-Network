import { useMutation } from '@tanstack/react-query';

import { replaceSession } from '@/auth/session';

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

/**
 * `POST /me/password`: answers a new session for this device, and the old tokens are dead:
 * keep the new ones. Every other device of the account is signed out.
 */
export function useChangePassword() {
  return useMutation({
    mutationFn: (body: { current_password: string; new_password: string }) =>
      unwrap(api.POST('/me/password', { body })),
    onSuccess: (session) => replaceSession(session),
  });
}

/** `POST /me/email`: a code goes to the new address; the old one stays in use until it is typed. */
export function useChangeEmail() {
  return useMutation({
    mutationFn: (body: { new_email: string; password: string }) =>
      unwrap(api.POST('/me/email', { body })),
  });
}
