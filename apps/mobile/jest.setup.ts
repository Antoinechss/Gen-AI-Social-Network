import { notifyManager } from '@tanstack/react-query';
import 'react-native-gesture-handler/jestSetup';

import { setUpTests } from 'react-native-reanimated';

// Gesture-handler asks the worklets runtime for its UI thread holder as soon as it loads, which
// the test build of worklets doesn't have. Nothing here runs on a UI thread.
jest.mock(
  'react-native-gesture-handler/lib/module/handlers/gestures/installUIRuntimeBindings',
  () => ({
    installUIRuntimeBindings: jest.fn(),
  }),
);

// Margin for cold compiles on low-memory machines (default: 5 s). With a cold Jest cache,
// modules loaded lazily (e.g. Expo's URL polyfill, Pressable) compile inside the first test
// that uses them, on that test's clock: the feed-paging hook tests took up to 2.8 s on an
// 8 GB Mac that was swapping, against about 40 ms warm. If a test times out in CI, find
// the cause instead of raising this.
jest.setTimeout(15_000);

// Reanimated's Jest mode: animations run on fake timers, styles are inspectable.
setUpTests();

// TanStack batches observer notifications on a timer; flush them synchronously so
// state updates land inside RNTL's act() instead of after the test.
notifyManager.setScheduler((callback) => callback());

// In-memory expo-secure-store (the native module isn't available under Jest).
jest.mock('expo-secure-store', () => {
  const store = new Map<string, string>();
  return {
    getItemAsync: jest.fn(async (key: string) => store.get(key) ?? null),
    setItemAsync: jest.fn(async (key: string, value: string) => {
      store.set(key, value);
    }),
    getItem: jest.fn((key: string) => store.get(key) ?? null),
    setItem: jest.fn((key: string, value: string) => void store.set(key, value)),
    deleteItemAsync: jest.fn(async (key: string) => {
      store.delete(key);
    }),
    __store: store,
  };
});

// expo-notifications' native module isn't there under Jest; nobody has answered the prompt.
jest.mock('expo-notifications', () => ({
  AndroidImportance: { DEFAULT: 3 },
  setNotificationHandler: jest.fn(),
  setNotificationChannelAsync: jest.fn(async () => null),
  getPermissionsAsync: jest.fn(async () => ({ status: 'undetermined' })),
  requestPermissionsAsync: jest.fn(async () => ({ status: 'undetermined' })),
  getExpoPushTokenAsync: jest.fn(async () => ({ data: 'ExponentPushToken[testtesttesttesttest]' })),
}));

// Tapping the current tab needs a navigator, which most component tests don't render.
jest.mock('@/lib/useRetapScrollToTop', () => ({ useRetapScrollToTop: jest.fn() }));

// The status bar over full-screen media needs a navigator too (it has a test of its own).
jest.mock('@/components/MediaStatusBar', () => ({ MediaStatusBar: () => null }));

// No haptic engine under Jest.
jest.mock('expo-haptics', () => ({
  ImpactFeedbackStyle: { Light: 'light', Medium: 'medium', Heavy: 'heavy' },
  NotificationFeedbackType: { Success: 'success', Warning: 'warning', Error: 'error' },
  impactAsync: jest.fn(async () => undefined),
  selectionAsync: jest.fn(async () => undefined),
  notificationAsync: jest.fn(async () => undefined),
}));

// In-memory expo-file-system (the native module isn't available under Jest): just what the
// feed cache, the kept spawn look and the watched intros use.
jest.mock('expo-file-system', () => {
  const files = new Map<string, string>();
  class File {
    uri: string;
    constructor(...parts: (string | { uri: string })[]) {
      this.uri = parts.map((part) => (typeof part === 'string' ? part : part.uri)).join('/');
    }
    get exists() {
      return files.has(this.uri);
    }
    create() {
      if (!files.has(this.uri)) files.set(this.uri, '');
    }
    static downloadFileAsync = jest.fn(async (url: string, destination: File) => {
      files.set(destination.uri, url);
      return destination;
    });
    async write(content: string) {
      files.set(this.uri, content);
    }
    async arrayBuffer() {
      return new TextEncoder().encode(files.get(this.uri) ?? 'a voice note').buffer;
    }
    async text() {
      const content = files.get(this.uri);
      if (content === undefined) throw new Error('No such file');
      return content;
    }
    delete() {
      files.delete(this.uri);
    }
  }
  return {
    File,
    Paths: { cache: { uri: 'file:///cache' }, document: { uri: 'file:///document' } },
    __files: files,
  };
});

afterEach(() => {
  (jest.requireMock('expo-file-system') as { __files: Map<string, string> }).__files.clear();
  (
    jest.requireActual('./src/test/utils') as typeof import('./src/test/utils')
  ).clearTestQueryClients();
  (jest.requireMock('expo-secure-store') as { __store: Map<string, string> }).__store.clear();
});

// The waiting screen's pictures are read from their folder by Metro (`require.context`), which
// Jest doesn't have.
jest.mock('@/lib/spawn/waitingPictures', () => ({ WAITING_PICTURES: [1, 2, 3, 4, 5] }));

// expo-audio's native module isn't there under Jest: a recorder that records nothing. Tests set
// `__mic` to refuse the permission or to fail.
jest.mock('expo-audio', () => {
  const mic = { granted: true, fail: false, metering: -20 as number | undefined };
  const recorder = {
    uri: 'file:///cache/vision.m4a' as string | null,
    prepareToRecordAsync: jest.fn(async () => {
      if (mic.fail) throw new Error('No microphone');
    }),
    record: jest.fn(),
    stop: jest.fn(async () => undefined),
    getStatus: jest.fn(() => ({ metering: mic.metering })),
  };
  return {
    RecordingPresets: { HIGH_QUALITY: {} },
    requestRecordingPermissionsAsync: jest.fn(async () => ({ granted: mic.granted })),
    setAudioModeAsync: jest.fn(async () => undefined),
    useAudioRecorder: () => recorder,
    __mic: mic,
    __recorder: recorder,
  };
});

// The native glass and blur views aren't in Jest: plain views that keep their props. Glass is
// reported as available so the buttons' own glass path is the one under test.
jest.mock('expo-glass-effect', () => {
  const { View } = jest.requireActual<typeof import('react-native')>('react-native');
  return {
    GlassView: View,
    GlassContainer: View,
    isLiquidGlassAvailable: jest.fn(() => false),
    isGlassEffectAPIAvailable: jest.fn(() => false),
  };
});
jest.mock('expo-blur', () => {
  const { View } = jest.requireActual<typeof import('react-native')>('react-native');
  return { BlurView: View };
});

// The library's own stand-in (no insets), for screens rendered without its provider. A test
// that needs other values mocks it itself.
jest.mock(
  'react-native-safe-area-context',
  () => jest.requireActual('react-native-safe-area-context/jest/mock').default,
);

// The accounts of the other tests have agreed to the AI providers already; the sheet that asks
// has a test of its own (AiConsent.test.tsx), which takes this out.
jest.mock('@/lib/aiConsent', () => ({
  ...jest.requireActual<typeof import('./src/lib/aiConsent')>('./src/lib/aiConsent'),
  hasAiConsent: () => true,
}));
