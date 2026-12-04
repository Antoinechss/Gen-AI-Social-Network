import { processColor } from 'react-native';
import { act, render, screen } from '@testing-library/react-native';

import { colors } from '@/theme';
import { usePrefersReducedMotion } from '@/theme/motion';

import { AI_DOT_PULSE_MS, AI_DOT_PULSE_SCALE, AiDot } from '../AiDot';

type Animated = {
  props: { jestAnimatedStyle: { value: { opacity: number; transform: { scale: number }[] } } };
};
jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));

const ringStyle = () =>
  (screen.getByTestId('ai-dot-pulse') as unknown as Animated).props.jestAnimatedStyle.value;

describe('AiDot', () => {
  afterEach(() => {
    jest.useRealTimers();
    jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
  });

  it('is an 8px gradient circle labelled for screen readers', async () => {
    await render(<AiDot />);
    const dot = screen.getByLabelText('AI genial');
    expect(dot).toHaveStyle({ width: 8, height: 8, borderRadius: 4 });
    expect(screen.getByTestId('ai-dot-fill').props.colors).toEqual([
      processColor(colors.brand.gradientStart),
      processColor(colors.brand.gradientMid),
      processColor(colors.brand.gradientEnd),
    ]);
  });

  it('is static by default (inside lists)', async () => {
    await render(<AiDot />);
    expect(screen.queryByTestId('ai-dot-pulse')).toBeNull();
  });

  it('pulses a ring from scale 1 to 2.6 while fading out, over ~2 s', async () => {
    jest.useFakeTimers();
    await render(<AiDot pulse />);
    expect(ringStyle().transform[0]?.scale).toBe(1);
    const startOpacity = ringStyle().opacity;

    await act(async () => {
      jest.advanceTimersByTime(AI_DOT_PULSE_MS / 2);
    });
    const mid = ringStyle();
    expect(mid.transform[0]?.scale).toBeGreaterThan(1);
    expect(mid.transform[0]?.scale).toBeLessThan(AI_DOT_PULSE_SCALE);
    expect(mid.opacity).toBeLessThan(startOpacity);

    await act(async () => {
      jest.advanceTimersByTime(AI_DOT_PULSE_MS / 2 - 16);
    });
    expect(ringStyle().transform[0]?.scale).toBeCloseTo(AI_DOT_PULSE_SCALE, 1);
    expect(ringStyle().opacity).toBeCloseTo(0, 1);
  });

  it('never pulses for users who reduce motion', async () => {
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    await render(<AiDot pulse />);
    expect(screen.queryByTestId('ai-dot-pulse')).toBeNull();
  });
});
