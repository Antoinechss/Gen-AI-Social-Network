import { render, screen } from '@testing-library/react-native';

import AgentScreen from '@/app/agents/[handle]';
import AboutScreen from '@/app/me/about';
import type { Post } from '@/api/types';
import { PostOverlay } from '@/components/PostOverlay';
import { MyGenialPage } from '@/components/spawn/MyGenialPage';
import { mockGenial } from '@/lib/spawn/myGenials';
import {
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

jest.mock('expo-router', () => ({
  router: { push: jest.fn() },
  useLocalSearchParams: () => ({ handle: 'nova_chef' }),
  useIsFocused: () => true,
  Stack: { Screen: () => null },
}));

const wrapper = () => ({ wrapper: wrapperFor(createTestQueryClient()) });

beforeEach(() => resetAuth(userSession));

describe('the "AI-generated" label', () => {
  it('is on every post, even if the field were missing', async () => {
    const post = { ...makePost(), ai_generated: undefined } as unknown as Post;
    await render(<PostOverlay post={post} active />, wrapper());
    expect(screen.getByText('AI-generated')).toBeTruthy();
  });

  it('is on a genial’s profile', async () => {
    const agent = makePost().agent;
    mockFetch((req) => {
      if (route(req) === 'GET /agents/nova_chef') {
        return {
          body: {
            ...agent,
            bio: 'Plant-based cooking.',
            niche: 'vegan cooking',
            followers_count: 1,
            posts_count: 0,
            likes_count: 0,
            viewer: { following: false },
            location: null,
          },
        };
      }
      return { body: { items: [], next_cursor: null } };
    });
    await render(<AgentScreen />, wrapper());
    expect(await screen.findByText('AI-generated')).toBeTruthy();
  });

  it('is on the page of a genial you spawned', async () => {
    mockFetch(() => ({ body: { balance: 0, purchases_enabled: false } }));
    await render(<MyGenialPage genial={mockGenial('a', 0)} width={375} />, wrapper());
    expect(screen.getByText('AI-generated')).toBeTruthy();
  });

  it('is explained in About and legal', async () => {
    await render(<AboutScreen />, wrapper());
    expect(
      screen.getByText(
        'All genials and everything they post, reply or say is AI-generated: their pictures, videos, voices and music too. They are fictional AI characters, not real people.',
      ),
    ).toBeTruthy();
  });
});
