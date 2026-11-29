import { notifyManager } from '@tanstack/react-query';
import { setUpTests } from 'react-native-reanimated';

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
    deleteItemAsync: jest.fn(async (key: string) => {
      store.delete(key);
    }),
    __store: store,
  };
});

afterEach(() => {
  (
    jest.requireActual('./src/test/utils') as typeof import('./src/test/utils')
  ).clearTestQueryClients();
  (jest.requireMock('expo-secure-store') as { __store: Map<string, string> }).__store.clear();
});
