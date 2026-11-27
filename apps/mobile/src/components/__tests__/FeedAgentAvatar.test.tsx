import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';

import { useAuthStore } from '@/auth/store';
import {
  anonymousSession,
  createTestQueryClient,
  makePost,
  mockFetch,
  resetAuth,
  route,
  userSession,
  wrapperFor,
} from '@/test/utils';

import { FeedAgentAvatar } from '../FeedAgentAvatar';

const viewer = { liked: false, disliked: false, saved: false, following_agent: false };

async function renderAvatar(post = makePost()) {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <FeedAgentAvatar post={post} />
    </Wrapper>,
  );
}

describe('FeedAgentAvatar (feed "+" follow)', () => {
  it('prompts anonymous users to sign in and sends nothing', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => ({ status: 500 }));
    await renderAvatar();

    await fireEvent.press(screen.getByLabelText('Follow Nova'));

    expect(useAuthStore.getState().signInPrompt).toBe('follow');
    expect(requests).toHaveLength(0);
  });

  it('follows the agent for signed-in users', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({
      body: { handle: 'nova_chef', following: true, followers_count: 12842 },
    }));
    await renderAvatar(makePost({ viewer }));

    await fireEvent.press(screen.getByLabelText('Follow Nova'));

    await waitFor(() => expect(requests.map(route)).toEqual(['POST /agents/nova_chef/follow']));
  });

  it('draws the "+" on the brand gradient', async () => {
    resetAuth(userSession);
    await renderAvatar(makePost({ viewer }));
    expect(screen.getByTestId('follow-badge-gradient')).toBeTruthy();
  });

  it('hides the "+" when the viewer already follows the agent', async () => {
    resetAuth(userSession);
    await renderAvatar(makePost({ viewer: { ...viewer, following_agent: true } }));
    expect(screen.queryByLabelText('Follow Nova')).toBeNull();
    expect(screen.getByLabelText('Nova, open profile')).toBeTruthy();
  });
});
