import { useEffect, useState } from 'react';

import { selectUser, useAuthStore } from '@/auth/store';

import { loadPendingEmail, onPendingEmailChange } from './pendingEmail';

/** The address this account is waiting on a code for, or null. */
export function usePendingEmail(): string | null {
  const owner = useAuthStore(selectUser)?.id ?? null;
  const [state, setState] = useState<{ owner: string | null; email: string | null }>({
    owner,
    email: null,
  });
  useEffect(() => {
    let alive = true;
    if (!owner) return;
    const read = () =>
      void loadPendingEmail(owner).then((email) => {
        if (alive) setState({ owner, email });
      });
    read();
    const stop = onPendingEmailChange(read);
    return () => {
      alive = false;
      stop();
    };
  }, [owner]);
  // Never another account's address while this one's is being read.
  return state.owner === owner ? state.email : null;
}
