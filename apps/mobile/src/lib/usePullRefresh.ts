import { useCallback, useState } from 'react';

/**
 * What a list's pull to refresh needs. The spinner shows for the reader's own pull only:
 * reading again by itself (on coming back to the app) stays quiet.
 */
export function usePullRefresh(refresh: () => unknown) {
  const [refreshing, setRefreshing] = useState(false);
  const onRefresh = useCallback(() => {
    setRefreshing(true);
    void Promise.resolve(refresh()).finally(() => setRefreshing(false));
  }, [refresh]);
  return { refreshing, onRefresh };
}
