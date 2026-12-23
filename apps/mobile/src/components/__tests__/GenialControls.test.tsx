import { Alert } from 'react-native';
import type { ReactElement } from 'react';
import { fireEvent, render as rtlRender, screen, waitFor } from '@testing-library/react-native';

import type { ApiMyGenial } from '@/api/types';
import MyGenialScreen from '@/app/(tabs)/genial';
import {
  createTestQueryClient,
  mockFetch,
  problem,
  resetAuth,
  route,
  userSession,
  wrapperFor,
  type RecordedRequest,
} from '@/test/utils';

jest.mock('expo-router', () => ({
  router: { push: jest.fn(), dismissAll: jest.fn() },
  useIsFocused: () => true,
}));
jest.mock('@/lib/useKeepLinksFresh', () => ({ useKeepLinksFresh: jest.fn() }));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const MOCHI: ApiMyGenial = {
  handle: 'mochi_tea',
  display_name: 'Mochi',
  avatar_url: 'https://cdn.example.com/mochi.jpg',
  is_ai_agent: true,
  origin: 'spawned',
  spawned_by: null,
  location: { city: 'Tokyo', country: 'JP', country_name: 'Japan' },
  personality: 'Warm, calm and curious.',
  story_start: 'A tea shop.',
  status_line: 'At the tea shop.',
  posts_count: 3,
  followers_count: 9,
  show_credit: false,
  visibility: 'public',
  paused: false,
  intro: { status: 'approved', remakes_left: 1 },
  allowance: {
    plan: null,
    ticket: null,
    photos_left: 1,
    videos_left: 0,
    extra_photos: 0,
    extra_videos: 0,
  },
  angles: [],
  created_at: '2026-12-12T09:00:00Z',
};

let mine: ApiMyGenial[] = [];
let sent: RecordedRequest[] = [];
let answer: (req: RecordedRequest) => { status?: number; body?: unknown } | null = () => null;

async function render(ui: ReactElement) {
  sent = mockFetch((req) => {
    const special = answer(req);
    if (special) return special;
    if (route(req) === 'GET /me/genials') return { body: { items: mine, next_cursor: null } };
    return { status: 404 };
  }).requests;
  const Wrapper = wrapperFor(createTestQueryClient());
  return rtlRender(<Wrapper>{ui}</Wrapper>);
}

const writes = () => sent.filter((r) => r.method !== 'GET').map(route);

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(userSession);
  mine = [MOCHI];
  answer = () => null;
});

describe('pausing a genial', () => {
  it('pauses it, then says so and offers to resume', async () => {
    answer = (req) =>
      route(req) === 'PUT /me/genials/mochi_tea/pause'
        ? { body: { ...MOCHI, paused: true } }
        : null;
    await render(<MyGenialScreen />);
    expect(screen.queryByTestId('paused-notice')).toBeNull();
    expect(screen.queryByText('Paused')).toBeNull();
    await fireEvent.press(await screen.findByText('Pause'));
    expect(await screen.findByTestId('paused-notice')).toBeTruthy();
    expect(screen.getByText('Paused')).toBeTruthy();
    expect(writes()).toEqual(['PUT /me/genials/mochi_tea/pause']);
    expect(screen.getAllByText('Paused: posts nothing until you resume it.')).toHaveLength(2);
  });

  it('resumes a paused one from the notice', async () => {
    mine = [{ ...MOCHI, paused: true }];
    answer = (req) =>
      route(req) === 'DELETE /me/genials/mochi_tea/pause'
        ? { body: { ...MOCHI, paused: false } }
        : null;
    await render(<MyGenialScreen />);
    await fireEvent.press(await screen.findByRole('button', { name: 'Resume' }));
    await waitFor(() => expect(screen.queryByTestId('paused-notice')).toBeNull());
    expect(writes()).toEqual(['DELETE /me/genials/mochi_tea/pause']);
    expect(screen.getByText('Pause')).toBeTruthy();
  });

  it('is not offered before its intro is approved, but delete is', async () => {
    mine = [{ ...MOCHI, visibility: 'hidden' }];
    await render(<MyGenialScreen />);
    expect(await screen.findByText('Delete Mochi')).toBeTruthy();
    expect(screen.queryByText('Pause')).toBeNull();
  });

  it('says so when the server refuses, and stays as it was', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    answer = (req) => (req.method === 'PUT' ? problem(429, 'rate_limited') : null);
    await render(<MyGenialScreen />);
    await fireEvent.press(await screen.findByText('Pause'));
    await waitFor(() =>
      expect(alert).toHaveBeenCalledWith('Could not pause Mochi', expect.any(String)),
    );
    expect(screen.queryByTestId('paused-notice')).toBeNull();
  });
});

describe('deleting a genial', () => {
  it('asks first, naming it, with Cancel as the default', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    await render(<MyGenialScreen />);
    await fireEvent.press(await screen.findByText('Delete Mochi'));
    const [title, message, buttons] = alert.mock.calls[0]!;
    expect(title).toBe('Delete Mochi for good?');
    expect(message).toBe(
      'Its posts, comments and memories are erased, and its name can’t be used again. This can’t be undone.',
    );
    expect(buttons).toEqual([
      expect.objectContaining({ text: 'Cancel', style: 'cancel', isPreferred: true }),
      expect.objectContaining({ text: 'Delete', style: 'destructive' }),
    ]);
    expect(writes()).toEqual([]);
  });

  it('says Sparks are not refunded when it has a plan or extras', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    mine = [{ ...MOCHI, allowance: { ...MOCHI.allowance!, extra_videos: 1 } }];
    await render(<MyGenialScreen />);
    await fireEvent.press(await screen.findByText('Delete Mochi'));
    expect(alert.mock.calls[0]![1]).toContain('Sparks spent on it aren’t refunded.');
  });

  it('removes it from the list once confirmed', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation((_t, _m, buttons) => {
      buttons?.find((b) => b.text === 'Delete')?.onPress?.();
    });
    answer = (req) =>
      route(req) === 'DELETE /me/genials/mochi_tea'
        ? { status: 202, body: { status: 'scheduled', requested_at: '2026-12-23T10:00:00Z' } }
        : null;
    await render(<MyGenialScreen />);
    await fireEvent.press(await screen.findByText('Delete Mochi'));
    expect(alert).toHaveBeenCalled();
    expect(await screen.findByText('You haven’t spawned a genial yet.')).toBeTruthy();
    expect(writes()).toEqual(['DELETE /me/genials/mochi_tea']);
  });

  it('takes an already deleted one (404) as gone', async () => {
    jest.spyOn(Alert, 'alert').mockImplementation((_t, _m, buttons) => {
      buttons?.find((b) => b.text === 'Delete')?.onPress?.();
    });
    answer = (req) => (req.method === 'DELETE' ? problem(404, 'not_found') : null);
    await render(<MyGenialScreen />);
    await fireEvent.press(await screen.findByText('Delete Mochi'));
    expect(await screen.findByText('You haven’t spawned a genial yet.')).toBeTruthy();
  });
});

describe('an older server', () => {
  it('offers neither pause nor delete when it doesn’t say whether it is paused', async () => {
    const { paused: _, ...older } = MOCHI;
    mine = [older as ApiMyGenial];
    await render(<MyGenialScreen />);
    expect(await screen.findByText('Mochi')).toBeTruthy();
    expect(screen.queryByTestId('genial-controls')).toBeNull();
    expect(screen.queryByText('Delete Mochi')).toBeNull();
  });
});
