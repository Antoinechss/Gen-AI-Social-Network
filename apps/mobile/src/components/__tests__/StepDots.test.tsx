import { act, render, screen } from '@testing-library/react-native';

import { usePrefersReducedMotion } from '@/theme/motion';

import { StepDots } from '../spawn/StepDots';

jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));

const states = () => screen.getAllByTestId(/^step-(done|now|next)$/).map((dot) => dot.props.testID);

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

it('fills the steps that are done, marks the one being made, and leaves the rest', async () => {
  await render(<StepDots phase="creating" step="drawing_looks" />);
  expect(states()).toEqual(['step-done', 'step-now', 'step-next']);
  expect(screen.getByLabelText('Step 2 of 3')).toBeTruthy();
});

it('has its own steps for the second wait', async () => {
  await render(<StepDots phase="spawning" step="setting_up" />);
  expect(states()).toEqual(['step-done', 'step-now']);
  expect(screen.getByLabelText('Step 2 of 2')).toBeTruthy();
});

it('leaves everything to come while queued or paused', async () => {
  await render(<StepDots phase="creating" step="queued" />);
  expect(states()).toEqual(['step-next', 'step-next', 'step-next']);
  expect(screen.getByLabelText('Starting')).toBeTruthy();
});

it('breathes on the current step', async () => {
  await render(<StepDots phase="creating" step="writing_profile" />);
  const now = () => screen.getByTestId('step-now').props.jestAnimatedStyle?.value?.opacity;
  await act(async () => void jest.advanceTimersByTime(700));
  expect(now()).toBeLessThan(0.9);
});

it('stands still, a little larger, with reduced motion', async () => {
  jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
  await render(<StepDots phase="creating" step="writing_profile" />);
  await act(async () => void jest.advanceTimersByTime(1500));
  expect(screen.getByTestId('step-now').props.jestAnimatedStyle?.value?.opacity).toBe(1);
  expect(screen.getByTestId('step-now')).toHaveStyle({ width: 22, height: 22 });
});
