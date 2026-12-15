import { StyleSheet } from 'react-native';
import { fireEvent, render, screen } from '@testing-library/react-native';

import { LookImage, frameRatio } from '../spawn/LookImage';
import { Turntable } from '../spawn/Turntable';

jest.mock('react-native-safe-area-context', () => ({
  SafeAreaProvider: ({ children }: { children: React.ReactNode }) => children,
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

describe('frameRatio', () => {
  it('is the picture shape, within limits, and a portrait when unknown', () => {
    expect(frameRatio(1000, 1000)).toBe(1);
    expect(frameRatio(800, 1000)).toBeCloseTo(0.8);
    expect(frameRatio(100, 1000)).toBe(0.5);
    expect(frameRatio(5000, 1000)).toBe(1.6);
    expect(frameRatio(0, 0)).toBe(0.8);
  });
});

describe('LookImage', () => {
  const frameHeight = (label: string) =>
    StyleSheet.flatten(screen.getByTestId(`look-image-${label}`).parent!.props.style).height;

  it('keeps one shape for a tile of the pick screen', async () => {
    await render(<LookImage uri="https://cdn.example.com/a.jpg" label="Look 1" width={200} />);
    await fireEvent(screen.getByTestId('look-image-Look 1'), 'load', {
      nativeEvent: { source: { width: 1000, height: 1000 } },
    });
    expect(frameHeight('Look 1')).toBe(250);
  });

  it('takes the picture shape once it has loaded, and shows all of it', async () => {
    await render(<LookImage uri="https://cdn.example.com/a.jpg" label="Front" width={200} fit />);
    expect(frameHeight('Front')).toBe(250); // a portrait until it is known
    await fireEvent(screen.getByTestId('look-image-Front'), 'load', {
      nativeEvent: { source: { width: 1000, height: 1000 } },
    });
    expect(frameHeight('Front')).toBe(200);
    expect(screen.getByTestId('look-image-Front').props.contentFit).toBe('contain');
  });
});

describe('Turntable', () => {
  const angles = [
    { name: 'Front', uri: 'https://cdn.example.com/front.jpg' },
    { name: 'Side', uri: 'https://cdn.example.com/side.jpg' },
  ];

  it('opens a picture full screen, with its other angles to swipe to', async () => {
    await render(<Turntable genial={{ angles, avatar: '' }} width={400} />);
    expect(screen.queryByTestId('turntable-viewer')).toBeNull();

    await fireEvent.press(screen.getByRole('button', { name: 'Side, open full screen' }));

    expect(screen.getByTestId('turntable-viewer')).toBeTruthy();
    expect(screen.getByText('Side, 2 of 2')).toBeTruthy();
    expect(screen.getByTestId('zoom-image-Front')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByTestId('turntable-viewer')).toBeNull();
  });

  it('opens the profile picture alone, with no counter', async () => {
    await render(
      <Turntable
        genial={{ angles: [], avatar: 'https://cdn.example.com/avatar.jpg' }}
        width={400}
      />,
    );
    await fireEvent.press(
      screen.getByRole('button', { name: 'Profile picture, open full screen' }),
    );
    expect(screen.getByTestId('turntable-viewer')).toBeTruthy();
    expect(screen.queryByText(/ of /)).toBeNull();
  });

  it('has nothing to open for placeholders that are not drawn yet', async () => {
    await render(<Turntable genial={{ angles: [], avatar: '' }} width={400} />);
    expect(screen.queryByRole('button', { name: /open full screen/ })).toBeNull();
  });
});
