import { render, screen } from '@testing-library/react-native';

import RootLayout from '@/app/_layout';
import { mediaHeader } from '@/lib/mediaHeader';
import { colors } from '@/theme';

const mockOptions: Record<string, unknown> = {};
let mockFocused = true;
let mockSegments: string[] = [];

jest.mock('expo-router', () => {
  function Stack({ children }: { children: React.ReactNode }) {
    return children;
  }
  Stack.Screen = function Screen({ name, options }: { name: string; options?: unknown }) {
    mockOptions[name] = options;
    return null;
  };
  return {
    Stack,
    SplashScreen: { preventAutoHideAsync: jest.fn(), hideAsync: jest.fn() },
    router: { push: jest.fn() },
    useIsFocused: () => mockFocused,
    useSegments: () => mockSegments,
  };
});
jest.mock('expo-status-bar', () => {
  const { Text } = jest.requireActual<typeof import('react-native')>('react-native');
  return { StatusBar: ({ style }: { style: string }) => <Text>status bar {style}</Text> };
});
jest.mock('@/theme/fonts', () => ({ useAppFonts: () => [true, null] }));
jest.mock('@/lib/push/usePushRegistration', () => ({ usePushRegistration: jest.fn() }));
jest.mock('@/views/appEvents', () => ({ useAppEvents: jest.fn() }));
jest.mock('@/auth/session', () => ({ bootstrapSession: jest.fn(async () => undefined) }));
jest.mock('@/api/hooks/config', () => ({ useLoadAppConfig: jest.fn() }));
jest.mock('@/components/HeroOverlay', () => ({ HeroOverlay: () => null }));
jest.mock('@/components/PostPreview', () => ({ PostPreview: () => null }));
jest.mock('@/auth/store', () => ({
  selectIdentity: () => null,
  useAuthStore: (select: (state: object) => unknown) =>
    select({ status: 'loading', signInPrompt: null, bootstrap: jest.fn() }),
}));

// The real one, not the stub every other test gets.
const { MediaStatusBar } = jest.requireActual<typeof import('@/components/MediaStatusBar')>(
  '@/components/MediaStatusBar',
);

beforeEach(() => {
  mockFocused = true;
  mockSegments = [];
});

it('gives a post full screen a header with nothing behind it', async () => {
  await render(<RootLayout />);
  for (const name of ['posts/[postId]/index', 'agent-feed']) {
    expect(mockOptions[name]).toEqual(expect.objectContaining(mediaHeader));
  }
  // Said outright: the app's own headers are light, and would show through otherwise.
  expect(mediaHeader.headerStyle.backgroundColor).toBe('transparent');
  expect(mediaHeader.headerTransparent).toBe(true);
  expect(mediaHeader.headerTintColor).toBe(colors.text.onMedia);
});

it('has light status bar text over the media, and under a sheet, but nowhere else', async () => {
  const view = await render(<MediaStatusBar />);
  expect(screen.getByText('status bar light')).toBeTruthy();

  mockFocused = false;
  mockSegments = ['posts', '[postId]', 'comments'];
  await view.rerender(<MediaStatusBar />);
  expect(screen.getByText('status bar light')).toBeTruthy();

  mockSegments = ['agents', '[handle]'];
  await view.rerender(<MediaStatusBar />);
  expect(screen.queryByText('status bar light')).toBeNull();

  // A sheet over that other screen does not bring it back.
  mockSegments = ['report'];
  await view.rerender(<MediaStatusBar />);
  expect(screen.queryByText('status bar light')).toBeNull();
});
