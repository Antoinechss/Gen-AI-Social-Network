import { act, render, screen, waitFor } from '@testing-library/react-native';

import { queryKeys } from '@/api/queryKeys';
import type { AgentProfile } from '@/api/types';
import { markEngaged, useEngagement } from '@/lib/engagement';
import { noteSeen, resetSeen } from '@/lib/seenScores';
import {
  anonymousSession,
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  wrapperFor,
} from '@/test/utils';

import { FeedScoreChip } from '../FeedScore';

jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => true) }));

const agent = (score: number): AgentProfile =>
  ({
    handle: 'nova_chef',
    display_name: 'Nova',
    niche: 'food',
    avatar_url: null,
    is_ai_agent: true,
    bio: '',
    followers_count: 1,
    likes_count: 1,
    posts_count: 1,
    origin: 'house',
    popularity: { score, change_7d: 1, updated_at: '2026-12-23T09:00:00Z' },
  }) as unknown as AgentProfile;

async function showChip(score: number, active = true) {
  mockFetch((req) =>
    route(req) === 'GET /agents/nova_chef' ? { body: agent(score) } : { status: 404 },
  );
  const client = createTestQueryClient();
  client.setQueryData(queryKeys.agent('nova_chef'), agent(score));
  const Wrapper = wrapperFor(client);
  const post = makePost();
  await render(
    <Wrapper>
      <FeedScoreChip post={post} active={active} />
    </Wrapper>,
  );
  return post;
}

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(anonymousSession);
  resetSeen();
  useEngagement.setState({ pending: {} });
});

describe('the score since it was last seen', () => {
  it('remembers the score shown, and counts only a rise', async () => {
    expect(await noteSeen('nova_chef', 60)).toBe(0);
    expect(await noteSeen('nova_chef', 62)).toBe(2);
    expect(await noteSeen('nova_chef', 59)).toBe(0);
    expect(await noteSeen('nova_chef', 59)).toBe(0);
    resetSeen();
    // Kept on the phone: still known after the app starts again.
    expect(await noteSeen('nova_chef', 61)).toBe(2);
  });

  it('says nothing the first time a genial is seen', async () => {
    await showChip(62);
    await waitFor(() => expect(screen.getByTestId('score-chip')).toBeTruthy());
    expect(screen.queryByTestId('score-rise')).toBeNull();
  });

  it('says "+2" when the score went up since', async () => {
    await noteSeen('nova_chef', 60);
    await showChip(62);
    expect(await screen.findByLabelText('Up 2 since you last saw it')).toHaveTextContent('+2');
  });

  it('waits for the post to be on screen', async () => {
    await noteSeen('nova_chef', 60);
    await showChip(62, false);
    expect(screen.queryByTestId('score-rise')).toBeNull();
    expect(await noteSeen('nova_chef', 62)).toBe(2);
  });
});

describe('your like counts', () => {
  it('bursts once when the post on screen is liked, saved or commented on', async () => {
    const post = await showChip(55);
    expect(screen.queryByTestId('score-burst')).toBeNull();
    await act(async () => markEngaged(post.id));
    expect(await screen.findByTestId('score-burst')).toBeTruthy();
    expect(useEngagement.getState().pending[post.id]).toBeUndefined();
    // The number is the server's: it does not move.
    expect(screen.getByTestId('score-chip')).toHaveTextContent('55');
  });

  it('keeps a burst for when the post is back on screen', async () => {
    markEngaged('other-post');
    const post = makePost();
    markEngaged(post.id);
    await showChip(55);
    expect(await screen.findByTestId('score-burst')).toBeTruthy();
    expect(useEngagement.getState().take('other-post')).toBe(true);
  });
});
