import { renderHook } from '@testing-library/react-native';
import * as ExpoRouter from 'expo-router';

const { useRetapScrollToTop } =
  jest.requireActual<typeof import('../useRetapScrollToTop')>('../useRetapScrollToTop');

jest.mock('expo-router', () => ({ useScrollToTop: jest.fn() }));

it("hands the list to the router's scroll-to-top, which listens for the tab being tapped again", async () => {
  const ref = { current: null };
  await renderHook(() => useRetapScrollToTop(ref));
  expect(ExpoRouter.useScrollToTop).toHaveBeenCalledWith(ref);
});
