import { act, renderHook, waitFor } from '@testing-library/react-native';

import { useAuthStore } from '@/auth/store';
import { resetAuth, userSession } from '@/test/utils';

import { rememberGenial } from '../recentSearches';
import { useRecentSearches } from '../useRecentSearches';

const livia = { handle: 'livia', name: 'Livia', avatar: null };
const noah = { handle: 'noah', name: 'Noah', avatar: null };

beforeEach(() => resetAuth(userSession));

it('adds, removes and clears for whoever is signed in', async () => {
  const { result } = await renderHook(() => useRecentSearches());
  await act(async () => result.current.add(livia));
  await act(async () => result.current.add(noah));
  await waitFor(() => expect(result.current.items.map((g) => g.handle)).toEqual(['noah', 'livia']));
  await act(async () => result.current.remove('noah'));
  await waitFor(() => expect(result.current.items.map((g) => g.handle)).toEqual(['livia']));
  await act(async () => result.current.clear());
  await waitFor(() => expect(result.current.items).toEqual([]));
});

it('never shows one account’s searches to another', async () => {
  await rememberGenial(userSession.kind === 'user' ? userSession.user.id : '', livia);
  const { result } = await renderHook(() => useRecentSearches());
  await waitFor(() => expect(result.current.items).toHaveLength(1));

  await act(async () => {
    useAuthStore.getState().setSession({
      kind: 'user',
      accessToken: 'a',
      refreshToken: 'b',
      user: { id: 'other-account', username: 'kai_cooks', created_at: '2026-11-05T09:00:00Z' },
    });
  });
  expect(result.current.items).toEqual([]);
});
