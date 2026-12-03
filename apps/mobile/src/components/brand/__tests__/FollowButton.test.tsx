import { processColor, StyleSheet } from 'react-native';
import { fireEvent, render, screen } from '@testing-library/react-native';

import { colors, touchTarget } from '@/theme';

import { FollowButton } from '../FollowButton';

describe('FollowButton', () => {
  it('shows "Follow" with white text on the deeper brand gradient', async () => {
    await render(<FollowButton following={false} onPress={() => undefined} />);

    const gradient = screen.getByTestId('button-gradient');
    expect(gradient.props.colors).toEqual([
      processColor(colors.brand.textGradientStart),
      processColor(colors.brand.textGradientMid),
      processColor(colors.brand.textGradientEnd),
    ]);
    expect(screen.getByText('Follow')).toHaveStyle({ color: colors.text.onGradient });
    expect(colors.text.onGradient).toBe('#FFFFFF');
  });

  it('is at least 44pt tall', async () => {
    await render(<FollowButton following={false} onPress={() => undefined} />);
    const style = StyleSheet.flatten(screen.getByRole('button').props.style);
    expect(style.minHeight).toBeGreaterThanOrEqual(touchTarget);
  });

  it('calls onPress', async () => {
    const onPress = jest.fn();
    await render(<FollowButton following={false} onPress={onPress} />);
    await fireEvent.press(screen.getByRole('button', { name: 'Follow' }));
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it('shows "Following" without the gradient once followed', async () => {
    await render(<FollowButton following onPress={() => undefined} />);
    expect(screen.getByRole('button', { name: 'Following' })).toBeSelected();
    expect(screen.queryByTestId('button-gradient')).toBeNull();
    expect(screen.getByText('Following')).toHaveStyle({ color: colors.text.primary });
  });

  it('does not fire while disabled', async () => {
    const onPress = jest.fn();
    await render(<FollowButton following={false} onPress={onPress} disabled />);
    await fireEvent.press(screen.getByRole('button', { name: 'Follow' }));
    expect(onPress).not.toHaveBeenCalled();
  });
});
