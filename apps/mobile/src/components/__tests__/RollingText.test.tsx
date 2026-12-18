import { act, fireEvent, render, screen } from '@testing-library/react-native';

import { ROLL_MS, RollingText } from '@/components/RollingText';
import { usePrefersReducedMotion } from '@/theme/motion';

jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));

beforeEach(() => {
  jest.clearAllMocks();
  jest.mocked(usePrefersReducedMotion).mockReturnValue(false);
  jest.useFakeTimers();
});
afterEach(() => jest.useRealTimers());

/** Gives every digit its height, as the phone does once it has laid them out. */
async function layOut() {
  for (const node of screen.getAllByText(/^[0-9.KM]$/)) {
    await fireEvent(node, 'layout', {
      nativeEvent: { layout: { x: 0, y: 0, width: 8, height: 16 } },
    });
  }
}

describe('RollingText', () => {
  it('shows the number as it is, and rolls nothing when it first shows', async () => {
    await render(<RollingText value="128" variant="count" />);
    expect(screen.getAllByText(/^\d$/).map((node) => node.props.children)).toEqual(['1', '2', '8']);
    expect(screen.queryByTestId('rolling')).toBeNull();
  });

  it('rolls only the digit that changed', async () => {
    const { rerender } = await render(<RollingText value="128" variant="count" />);
    await layOut();
    await rerender(<RollingText value="129" variant="count" />);
    expect(screen.getAllByTestId('rolling')).toHaveLength(1);
    const rolling = screen.getByTestId('rolling');
    expect(rolling).toHaveTextContent('89');
  });

  it('rolls every digit that changed', async () => {
    const { rerender } = await render(<RollingText value="199" variant="count" />);
    await layOut();
    await rerender(<RollingText value="200" variant="count" />);
    expect(screen.getAllByTestId('rolling')).toHaveLength(3);
  });

  it('is still once the roll is over', async () => {
    const { rerender } = await render(<RollingText value="7" variant="count" />);
    await layOut();
    await rerender(<RollingText value="8" variant="count" />);
    expect(screen.getByTestId('rolling')).toBeTruthy();
    await act(async () => {
      jest.advanceTimersByTime(ROLL_MS + 50);
    });
    expect(screen.queryByTestId('rolling')).toBeNull();
    expect(screen.getByText('8')).toBeTruthy();
  });

  it('lines the digits up from the right when the number gets longer, and rolls only the old ones', async () => {
    const { rerender } = await render(<RollingText value="99" variant="count" />);
    await layOut();
    await rerender(<RollingText value="100" variant="count" />);
    // The two old places change (9 to 0); the new leading 1 is simply there.
    expect(screen.getAllByTestId('rolling')).toHaveLength(2);
  });

  it('leaves letters (1.8K) alone', async () => {
    const { rerender } = await render(<RollingText value="1.8K" variant="count" />);
    await layOut();
    await rerender(<RollingText value="1.9K" variant="count" />);
    expect(screen.getAllByTestId('rolling')).toHaveLength(1);
  });

  it('does not roll under reduced motion', async () => {
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    const { rerender } = await render(<RollingText value="5" variant="count" />);
    await layOut();
    await rerender(<RollingText value="6" variant="count" />);
    expect(screen.queryByTestId('rolling')).toBeNull();
    expect(screen.getByText('6')).toBeTruthy();
  });
});
