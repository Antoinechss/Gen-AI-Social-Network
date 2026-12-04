import { useQuery } from '@tanstack/react-query';

import { api } from '../api';
import { unwrap } from '../errors';
import { queryKeys } from '../queryKeys';

/** `GET /map`: where the genials are. Anonymous allowed. */
export function useMap() {
  return useQuery({ queryKey: queryKeys.map, queryFn: () => unwrap(api.GET('/map')) });
}
