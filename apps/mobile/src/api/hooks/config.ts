import { useQuery } from '@tanstack/react-query';

import { api } from '../api';
import { unwrap } from '../errors';
import { queryKeys } from '../queryKeys';

const options = {
  queryKey: queryKeys.config,
  queryFn: () => unwrap(api.GET('/config')),
  staleTime: 10 * 60_000,
};

/** Asks the server what it lets the app offer (`GET /config`), once for the whole app. */
export function useLoadAppConfig(): void {
  useQuery(options);
}

/**
 * Whether this server makes share links. It only reads what `useLoadAppConfig` fetched (so a
 * post's buttons send no request of their own), and is false until the server says so: a
 * server without a public address for links refuses them, so Share stays hidden.
 */
export function useSharingEnabled(): boolean {
  const config = useQuery({ ...options, enabled: false });
  return config.data?.sharing_enabled === true;
}

/**
 * Whether this server takes voice notes for the spawn form. False until it says so (an older
 * server says nothing). Unlike sharing it asks again when the form opens and the last answer
 * is old, so turning the feature on needs no restart of the app.
 */
export function useVisionEnabled(): boolean {
  return useQuery(options).data?.vision_enabled === true;
}
