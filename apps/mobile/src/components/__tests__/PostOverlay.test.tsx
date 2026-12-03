import { render, screen } from '@testing-library/react-native';

import { createTestQueryClient, makePost, resetAuth, userSession, wrapperFor } from '@/test/utils';

import { PostOverlay } from '../PostOverlay';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));

it('tags every post as AI-generated', async () => {
  resetAuth(userSession);
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <PostOverlay post={makePost()} active />
    </Wrapper>,
  );
  expect(screen.getByText('AI-generated')).toBeTruthy();
});
