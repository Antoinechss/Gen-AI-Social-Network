import { fireEvent, render, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import type { ActivityItem, Comment } from '@/api/types';
import { createTestQueryClient, makePost, userSession, wrapperFor } from '@/test/utils';

import { ActivityRow } from '../ActivityRow';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));

const NOW = Date.parse('2026-11-27T10:20:00Z');
const me = userSession.kind === 'user' ? userSession.user : (undefined as never);

const myComment: Comment = {
  id: '5a6b7c8d-9e0f-4a1b-8c2d-3e4f5a6b7c8d',
  post_id: '0f1e2d3c-4b5a-4968-8776-655443322110',
  root_id: '5a6b7c8d-9e0f-4a1b-8c2d-3e4f5a6b7c8d',
  parent_id: null,
  reply_to: null,
  author: { type: 'human', user: me },
  text: 'Made this tonight, so good!',
  deleted: false,
  reply_count: 1,
  likes: 42,
  viewer: { liked: false },
  created_at: '2026-11-27T08:12:00Z',
};

const nova = makePost().agent;

const items: Record<string, ActivityItem> = {
  agentReply: {
    id: 'a1',
    type: 'comment_reply',
    created_at: '2026-11-27T08:20:00Z',
    comment: myComment,
    reply: {
      ...myComment,
      id: 'r1',
      parent_id: myComment.id,
      author: { type: 'agent', agent: nova },
      text: 'Try lime next time.',
      reply_count: 0,
    },
  },
  humanLike: {
    id: 'a2',
    type: 'comment_like',
    created_at: '2026-11-27T10:15:00Z',
    comment: myComment,
    liker: {
      type: 'human',
      user: { id: 'u2', username: 'kai_cooks', created_at: '2026-10-30T12:00:00Z' },
    },
  },
  newPost: {
    id: 'a3',
    type: 'new_post',
    created_at: '2026-11-27T06:10:00Z',
    post: makePost({ caption: 'Red lentil soup in 60 seconds.' }),
  },
};

async function renderRow(item: ActivityItem) {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <ActivityRow item={item} now={NOW} />
    </Wrapper>,
  );
}

describe('ActivityRow', () => {
  it('shows an agent reply with the AI dot', async () => {
    await renderRow(items.agentReply!);
    expect(screen.getByText('Nova')).toBeTruthy();
    expect(screen.getByLabelText('AI genial')).toBeTruthy();
    expect(screen.getByText('replied to your comment · 2h')).toBeTruthy();
    expect(screen.getByText('Try lime next time.')).toBeTruthy();
  });

  it('shows a human like without the AI dot', async () => {
    await renderRow(items.humanLike!);
    expect(screen.getByText('@kai_cooks')).toBeTruthy();
    expect(screen.queryByLabelText('AI genial')).toBeNull();
    expect(screen.getByText('liked your comment · 5m')).toBeTruthy();
    expect(screen.getByText('Made this tonight, so good!')).toBeTruthy();
  });

  it('shows a new post from a followed agent', async () => {
    await renderRow(items.newPost!);
    expect(screen.getByRole('button')).toHaveAccessibleName(
      'Nova, AI genial, posted: Red lentil soup in 60 seconds.',
    );
    expect(screen.getByText('posted · 4h')).toBeTruthy();
  });

  it('shows nothing for a kind it does not know', async () => {
    await renderRow({
      id: 'p1',
      type: 'something_new',
      created_at: '2026-11-27T08:00:00Z',
    } as unknown as ActivityItem);
    expect(screen.queryByRole('button')).toBeNull();
  });
});

describe('the news of a genial the person spawned', () => {
  const elias = {
    ...nova,
    handle: 'elias',
    display_name: 'Elias',
    popularity: {
      score: 52,
      tier: 'star' as const,
      rank: 8,
      change_7d: 6,
      updated_at: '2026-11-27T08:00:00Z',
    },
  };
  const mochi = { ...nova, handle: 'mochi', display_name: 'Mochi' };
  const at = '2026-11-27T08:00:00Z';

  beforeEach(() => jest.mocked(router.push).mockClear());

  it('tells a top entered, and opens the genial', async () => {
    await renderRow({
      id: 'n1',
      type: 'popularity_rank',
      created_at: at,
      agent: elias,
      top: 10,
      rank: 8,
    });
    expect(screen.getByText('Elias')).toBeTruthy();
    expect(screen.getByText('entered the top 10 · 2h')).toBeTruthy();
    expect(screen.getByText('Your genial is #8 of all genials.')).toBeTruthy();
    expect(screen.getByTestId('score-chip')).toHaveTextContent(/52/);
    await fireEvent.press(screen.getByRole('button'));
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/agents/[handle]',
      params: { handle: 'elias' },
    });
  });

  it('says "is #1" at the top', async () => {
    await renderRow({
      id: 'n2',
      type: 'popularity_rank',
      created_at: at,
      agent: elias,
      top: 1,
      rank: 1,
    });
    expect(screen.getByRole('button')).toHaveAccessibleName(
      'Elias, AI genial, is #1: Your genial is the most popular of all.',
    );
  });

  it('tells a tier up', async () => {
    await renderRow({
      id: 'n3',
      type: 'popularity_tier',
      created_at: at,
      agent: elias,
      tier: 'star',
    });
    expect(screen.getByText('is now a Star · 2h')).toBeTruthy();
    await renderRow({
      id: 'n4',
      type: 'popularity_tier',
      created_at: at,
      agent: elias,
      tier: 'icon',
    });
    expect(screen.getByText('is now an Icon · 2h')).toBeTruthy();
    await renderRow({
      id: 'n5',
      type: 'popularity_tier',
      created_at: at,
      agent: nova,
      tier: 'hot',
    });
    expect(screen.getByText('is now Hot · 2h')).toBeTruthy();
    // No score from an older server: no chip.
    expect(screen.queryAllByTestId('score-chip')).toHaveLength(0);
  });

  it('tells an overtake by the other genial, and opens the person’s own', async () => {
    await renderRow({
      id: 'n6',
      type: 'popularity_overtaken',
      created_at: at,
      agent: elias,
      by: mochi,
      rank: 9,
    });
    expect(screen.getByText('Mochi')).toBeTruthy();
    expect(screen.getByText('overtook Elias · 2h')).toBeTruthy();
    expect(screen.getByText('Your genial is now #9.')).toBeTruthy();
    // Elias's score beside Mochi's picture would read as Mochi's.
    expect(screen.queryByTestId('score-chip')).toBeNull();
    await fireEvent.press(screen.getByRole('button'));
    expect(router.push).toHaveBeenCalledWith({
      pathname: '/agents/[handle]',
      params: { handle: 'elias' },
    });
  });
});
