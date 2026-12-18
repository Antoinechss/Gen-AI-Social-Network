import { useEffect, useState } from 'react';

import { useAuthStore } from '@/auth/store';

import {
  clearRecent,
  forgetGenial,
  loadRecent,
  rememberGenial,
  type RecentGenial,
} from './recentSearches';

/** The recent searches of whoever is signed in; another account has its own. */
export function useRecentSearches() {
  const owner = useAuthStore((s) => (s.session?.kind === 'user' ? s.session.user.id : 'anonymous'));
  const [state, setState] = useState<{ owner: string; items: RecentGenial[] }>({
    owner,
    items: [],
  });

  useEffect(() => {
    let alive = true;
    void loadRecent(owner).then((items) => {
      if (alive) setState({ owner, items });
    });
    return () => {
      alive = false;
    };
  }, [owner]);

  // Never the last account's list while this one's is being read.
  const items = state.owner === owner ? state.items : [];
  const apply = (next: Promise<RecentGenial[]>) =>
    void next.then((i) => setState({ owner, items: i }));

  return {
    items,
    add: (genial: RecentGenial) => apply(rememberGenial(owner, genial)),
    remove: (handle: string) => apply(forgetGenial(owner, handle)),
    clear: () => apply(clearRecent(owner).then(() => [])),
  };
}
