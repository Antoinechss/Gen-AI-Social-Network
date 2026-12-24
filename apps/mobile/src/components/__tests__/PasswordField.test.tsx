import { fireEvent, render, screen } from '@testing-library/react-native';

import { PasswordField } from '../ui';

jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => true) }));

describe('PasswordField', () => {
  it('hides the password until the eye is tapped, and hides it again', async () => {
    await render(<PasswordField accessibilityLabel="Password" value="secret-123456" />);
    const field = screen.getByLabelText('Password');
    expect(field.props.secureTextEntry).toBe(true);

    await fireEvent.press(screen.getByRole('button', { name: 'Show password' }));
    expect(screen.getByLabelText('Password').props.secureTextEntry).toBe(false);

    await fireEvent.press(screen.getByRole('button', { name: 'Hide password' }));
    expect(screen.getByLabelText('Password').props.secureTextEntry).toBe(true);
    expect(screen.getByRole('button', { name: 'Show password' })).toBeTruthy();
  });

  it('never capitalises or corrects what is typed, even when shown', async () => {
    await render(<PasswordField accessibilityLabel="Password" />);
    await fireEvent.press(screen.getByRole('button', { name: 'Show password' }));
    const field = screen.getByLabelText('Password');
    expect(field.props.autoCapitalize).toBe('none');
    expect(field.props.autoCorrect).toBe(false);
  });
});
