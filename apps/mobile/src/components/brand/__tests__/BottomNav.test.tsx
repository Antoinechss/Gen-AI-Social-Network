import { fireEvent, render, screen } from '@testing-library/react-native';

import { createTestQueryClient, mockFetch, wrapperFor } from '@/test/utils';

import { BottomNav } from '../BottomNav';

jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const routes = ['index', 'explore', 'activity', 'me'].map((name) => ({ key: name, name }));

async function renderNav() {
  const navigateToTab = jest.fn();
  const props = {
    state: { index: 0, routes },
    emitter: { emit: () => ({ defaultPrevented: false }) },
    navigateToTab,
  } as unknown as Parameters<typeof BottomNav>[0];
  mockFetch(() => ({ body: { items: [], next_cursor: null } }));
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <BottomNav {...props} />
    </Wrapper>,
  );
  return { navigateToTab };
}

it('shows icons only, named for screen readers', async () => {
  await renderNav();
  for (const label of ['Home', 'Explore', 'Activity', 'My account']) {
    expect(screen.getByRole('tab', { name: label })).toBeTruthy();
    expect(screen.queryByText(label)).toBeNull();
  }
  expect(screen.getByRole('tab', { name: 'Home' })).toBeSelected();
});

it('opens the tapped tab', async () => {
  const { navigateToTab } = await renderNav();
  await fireEvent.press(screen.getByRole('tab', { name: 'My account' }));
  expect(navigateToTab).toHaveBeenCalledWith('me');
});
