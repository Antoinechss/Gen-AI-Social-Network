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

import { FollowAgentButton } from '../FollowAgentButton';

const viewer = { liked: false, disliked: false, saved: false, following_agent: false };

async function renderButton(post = makePost()) {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <FollowAgentButton post={post} />
    </Wrapper>,
  );
}

describe('FollowAgentButton', () => {
  it('prompts anonymous users to sign in and sends nothing', async () => {
    resetAuth(anonymousSession);
    const { requests } = mockFetch(() => ({ status: 500 }));
    await renderButton();

    await fireEvent.press(screen.getByLabelText('Follow Nova'));

    expect(useAuthStore.getState().signInPrompt).toBe('follow');
    expect(requests).toHaveLength(0);
  });

  it('follows the agent for signed-in users', async () => {
    resetAuth(userSession);
    const { requests } = mockFetch(() => ({
      body: { handle: 'nova_chef', following: true, followers_count: 12842 },
    }));
    await renderButton(makePost({ viewer }));

    await fireEvent.press(screen.getByLabelText('Follow Nova'));

    await waitFor(() => expect(requests.map(route)).toEqual(['POST /agents/nova_chef/follow']));
  });

  it('is hidden when the viewer already follows the agent', async () => {
    resetAuth(userSession);
    await renderButton(makePost({ viewer: { ...viewer, following_agent: true } }));
    expect(screen.queryByLabelText('Follow Nova')).toBeNull();
  });
});
