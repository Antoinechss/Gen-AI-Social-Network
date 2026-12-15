import { act, renderHook } from '@testing-library/react-native';

import { DOUBLE_TAP_MS, useTaps } from '../useTaps';

const tap = (x = 0, y = 0) => ({ nativeEvent: { locationX: x, locationY: y } }) as never;

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

it('is a single tap once the time for a second one has passed', async () => {
  const onTap = jest.fn();
  const onDoubleTap = jest.fn();
  const { result } = await renderHook(() => useTaps({ onTap, onDoubleTap }));

  await act(async () => result.current(tap()));
  expect(onTap).not.toHaveBeenCalled();
  await act(async () => void jest.advanceTimersByTime(DOUBLE_TAP_MS));

  expect(onTap).toHaveBeenCalledTimes(1);
  expect(onDoubleTap).not.toHaveBeenCalled();
});

it('is a double tap, and only that, for two taps close together', async () => {
  const onTap = jest.fn();
  const onDoubleTap = jest.fn();
  const { result } = await renderHook(() => useTaps({ onTap, onDoubleTap }));

  await act(async () => result.current(tap(10, 20)));
  await act(async () => void jest.advanceTimersByTime(DOUBLE_TAP_MS - 1));
  await act(async () => result.current(tap(30, 40)));
  await act(async () => void jest.advanceTimersByTime(1000));

  expect(onDoubleTap).toHaveBeenCalledWith(30, 40);
  expect(onTap).not.toHaveBeenCalled();
});

it('taps at once when nothing listens for a double tap', async () => {
  const onTap = jest.fn();
  const { result } = await renderHook(() => useTaps({ onTap }));
  await act(async () => result.current(tap()));
  expect(onTap).toHaveBeenCalledTimes(1);
});

it('drops a waiting tap when it goes away', async () => {
  const onTap = jest.fn();
  const { result, unmount } = await renderHook(() => useTaps({ onTap, onDoubleTap: jest.fn() }));
  await act(async () => result.current(tap()));
  await unmount();
  await act(async () => void jest.advanceTimersByTime(1000));
  expect(onTap).not.toHaveBeenCalled();
});
