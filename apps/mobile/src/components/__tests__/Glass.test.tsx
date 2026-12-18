import { AccessibilityInfo, Platform, StyleSheet } from 'react-native';
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { isGlassEffectAPIAvailable, isLiquidGlassAvailable } from 'expo-glass-effect';

import { GlassButton, GlassSurface } from '@/components/Glass';
import { colors } from '@/theme';

let reduceTransparency = false;
const handlers: ((on: boolean) => void)[] = [];

beforeEach(() => {
  reduceTransparency = false;
  handlers.length = 0;
  Platform.OS = 'ios';
  jest.mocked(isLiquidGlassAvailable).mockReturnValue(true);
  jest.mocked(isGlassEffectAPIAvailable).mockReturnValue(true);
  jest
    .spyOn(AccessibilityInfo, 'isReduceTransparencyEnabled')
    .mockImplementation(async () => reduceTransparency);
  jest.spyOn(AccessibilityInfo, 'addEventListener').mockImplementation(((
    _event: string,
    handler: (on: boolean) => void,
  ) => {
    handlers.push(handler);
    return { remove: jest.fn() };
  }) as unknown as typeof AccessibilityInfo.addEventListener);
});
afterEach(() => jest.restoreAllMocks());

const button = (props: Partial<Parameters<typeof GlassButton>[0]> = {}) => (
  <GlassButton icon="close" accessibilityLabel="Close" onPress={jest.fn()} {...props} />
);

describe('GlassButton', () => {
  it('is the system’s clear, interactive glass with no tint, where the iPhone has it', async () => {
    await render(button());
    const glass = screen.getByTestId('glass-surface');
    expect(glass.props.glassEffectStyle).toBe('clear');
    expect(glass.props.isInteractive).toBe(true);
    expect(glass.props.tintColor).toBeUndefined();
  });

  it('is a blur on an iPhone without it, with at most 20% white over it', async () => {
    jest.mocked(isLiquidGlassAvailable).mockReturnValue(false);
    await render(button());
    expect(screen.getByTestId('blur-surface')).toBeTruthy();
    expect(colors.glass.lighten).toBe('rgba(255,255,255,0.18)');
  });

  it('is a plain translucent fill on Android', async () => {
    Platform.OS = 'android';
    await render(button());
    expect(screen.getByTestId('flat-surface')).toBeTruthy();
    expect(screen.queryByTestId('blur-surface')).toBeNull();
  });

  it('has a thin edge, brightest at the top', async () => {
    await render(button());
    const edge = StyleSheet.flatten(screen.getByTestId('glass-edge').props.style);
    expect(edge.borderTopColor).toBe(colors.glass.edgeTop);
    expect(edge.borderColor).toBe(colors.glass.edge);
    expect(edge.borderWidth).toBeLessThanOrEqual(1);
  });

  it('turns into a solid light button with a dark icon under Reduce Transparency', async () => {
    reduceTransparency = true;
    await render(button());
    expect(await screen.findByTestId('solid-surface')).toBeTruthy();
    expect(screen.queryByTestId('glass-surface')).toBeNull();
  });

  it('follows the setting when it changes', async () => {
    await render(button());
    expect(screen.getByTestId('glass-surface')).toBeTruthy();
    await act(async () => handlers.forEach((notify) => notify(true)));
    expect(screen.getByTestId('solid-surface')).toBeTruthy();
  });

  it('is a circle with an icon and a pill with words', async () => {
    await render(
      <>
        {button()}
        {button({ icon: 'play-solid', title: 'Replay', accessibilityLabel: undefined })}
      </>,
    );
    const [circle, pill] = screen.getAllByTestId('glass-surface');
    expect(StyleSheet.flatten(circle?.props.style).borderRadius).toBe(22);
    expect(StyleSheet.flatten(circle?.props.style).width).toBe(44);
    expect(StyleSheet.flatten(pill?.props.style).width).toBeUndefined();
    expect(screen.getByText('Replay')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Replay' })).toBeTruthy();
  });

  it('answers a press, and never puts an opacity under 1 on the button holding the glass', async () => {
    const onPress = jest.fn();
    await render(button({ onPress }));
    const target = screen.getByRole('button', { name: 'Close' });
    await fireEvent(target, 'pressIn');
    const style = StyleSheet.flatten(screen.getByRole('button', { name: 'Close' }).props.style);
    expect(style.opacity === undefined || style.opacity === 1).toBe(true);
    await fireEvent(target, 'pressOut');
    await fireEvent.press(target);
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it('dims only the icon and the words when it can’t be pressed', async () => {
    await render(button({ icon: undefined, title: 'New voice', dimmed: true, disabled: true }));
    const style = StyleSheet.flatten(screen.getByText('New voice').props.style);
    expect(style.opacity).toBe(0.5);
    const glass = StyleSheet.flatten(screen.getByTestId('glass-surface').props.style);
    expect(glass.opacity).toBeUndefined();
  });
});

describe('the limit of three blurs', () => {
  it('gives the glass to three buttons, the fourth is flat, and a place is freed when one goes', async () => {
    const four = (
      <>
        {button({ accessibilityLabel: 'A' })}
        {button({ accessibilityLabel: 'B' })}
        {button({ accessibilityLabel: 'C' })}
      </>
    );
    const first = await render(four);
    expect(screen.getAllByTestId('glass-surface')).toHaveLength(3);

    const second = await render(button({ accessibilityLabel: 'D' }));
    expect(second.queryByTestId('glass-surface')).toBeNull();
    expect(second.getByTestId('flat-surface')).toBeTruthy();

    await first.unmount();
    const third = await render(button({ accessibilityLabel: 'E' }));
    expect(third.getByTestId('glass-surface')).toBeTruthy();
  });
});

describe('GlassSurface', () => {
  it('switches the system glass off instead of fading it', async () => {
    const { rerender } = await render(<GlassSurface radius={20} />);
    expect(screen.getByTestId('glass-surface').props.glassEffectStyle).toBe('clear');
    await rerender(<GlassSurface radius={20} visible={false} />);
    expect(screen.getByTestId('glass-surface').props.glassEffectStyle).toBe('none');
  });
});
