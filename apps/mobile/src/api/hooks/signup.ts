import { useQuery } from '@tanstack/react-query';

import { api } from '../api';
import { unwrap } from '../errors';
import { queryKeys } from '../queryKeys';

/**
 * Whether creating an account needs an invite code (the closed alpha). False until the
 * server says so, so a server without invite codes asks for nothing.
 */
export function useInviteRequired(enabled: boolean): boolean {
  const options = useQuery({
    queryKey: queryKeys.signupOptions,
    queryFn: () => unwrap(api.GET('/auth/signup-options')),
    enabled,
    staleTime: 60_000,
  });
  return options.data?.invite_required === true;
}
