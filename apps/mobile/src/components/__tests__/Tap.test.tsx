import { render, screen, userEvent } from '@testing-library/react-native';
import { StyleSheet } from 'react-native';

import { Tap, Text } from '@/components/ui';
import { event, one, send } from '@/test/gestures';

const opacityOf = (name: string) =>
  StyleSheet.flatten(screen.getByRole('button', { name }).props.style)?.opacity;

describe('Tap', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('dims while a finger is on it', async () => {
    await render(
      <Tap accessibilityRole="button" accessibilityLabel="Open" onPress={() => undefined}>
        <Text>Open</Text>
      </Tap>,
    );
    expect(opacityOf('Open')).toBeUndefined();
    await send(screen.getByRole('button', { name: 'Open' }), 'responderGrant', event(one(10)));
    expect(opacityOf('Open')).toBe(0.6);
  });

  it('is whole again after a press, which still presses', async () => {
    const onPress = jest.fn();
    const user = userEvent.setup({ advanceTimers: jest.advanceTimersByTime });
    await render(
      <Tap accessibilityRole="button" accessibilityLabel="Open" onPress={onPress}>
        <Text>Open</Text>
      </Tap>,
    );
    await user.press(screen.getByRole('button', { name: 'Open' }));
    expect(onPress).toHaveBeenCalledTimes(1);
    expect(opacityOf('Open')).toBeUndefined();
  });

  it('keeps its own style, also when that is a function, and takes another dimming', async () => {
    await render(
      <Tap
        accessibilityRole="button"
        accessibilityLabel="Tile"
        pressedOpacity={0.8}
        style={({ pressed }) => ({ width: pressed ? 10 : 20 })}
      >
        <Text>Tile</Text>
      </Tap>,
    );
    expect(StyleSheet.flatten(screen.getByRole('button', { name: 'Tile' }).props.style)).toEqual({
      width: 20,
    });
    await send(screen.getByRole('button', { name: 'Tile' }), 'responderGrant', event(one(10)));
    expect(StyleSheet.flatten(screen.getByRole('button', { name: 'Tile' }).props.style)).toEqual({
      width: 10,
      opacity: 0.8,
    });
  });
});
