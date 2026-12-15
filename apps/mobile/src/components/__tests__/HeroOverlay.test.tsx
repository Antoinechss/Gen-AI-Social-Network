import { act, render, screen } from '@testing-library/react-native';

import { useHero } from '@/lib/hero';

import { HeroOverlay } from '../HeroOverlay';

jest.mock('react-native/Libraries/Utilities/useWindowDimensions', () => ({
  __esModule: true,
  default: () => ({ width: 390, height: 844, scale: 3, fontScale: 1 }),
}));

beforeEach(() => {
  jest.useFakeTimers();
  useHero.getState().clear();
});
afterEach(() => jest.useRealTimers());

const box = { uri: 'https://cdn.example.com/t.jpg', x: 30, y: 200, width: 120, height: 150 };
const hero = () => screen.getByTestId('hero', { includeHiddenElements: true });
const frame = () => hero().props.jestAnimatedStyle?.value;

it('shows nothing until a tile starts it', async () => {
  await render(<HeroOverlay />);
  expect(screen.queryByTestId('hero')).toBeNull();
});

it('grows the thumbnail from its tile to the whole screen, then goes away', async () => {
  await render(<HeroOverlay />);
  await act(async () => useHero.getState().start(box));
  expect(frame()).toMatchObject({ left: 30, top: 200, width: 120, height: 150, opacity: 1 });

  await act(async () => void jest.advanceTimersByTime(150));
  expect(frame().width).toBeGreaterThan(120);

  await act(async () => void jest.advanceTimersByTime(400));
  expect(screen.queryByTestId('hero', { includeHiddenElements: true })).toBeNull();
  expect(useHero.getState().hero).toBeNull();
});

it('never takes a touch, and hides from screen readers', async () => {
  await render(<HeroOverlay />);
  await act(async () => useHero.getState().start(box));
  expect(hero().props.pointerEvents).toBe('none');
  expect(hero().props.accessibilityElementsHidden).toBe(true);
});
