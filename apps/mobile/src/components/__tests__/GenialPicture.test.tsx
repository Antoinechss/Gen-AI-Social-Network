import { Dimensions, StyleSheet } from 'react-native';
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

describe("Turntable, one carousel of the genial's pictures", () => {
  const link = (expires: number, name: string) =>
    `https://api.example.com/media/spawn/${expires}/sig${expires}/${name}.png`;
  const NAMES = [
    ['Front', 'aaaa'],
    ['Full length', 'bbbb'],
    ['Side', 'cccc'],
    ['Back', 'dddd'],
  ] as const;
  const angles = (expires: number) =>
    NAMES.map(([name, file]) => ({ name, uri: link(expires, file) }));
  const sources = (testID: string) =>
    [screen.getByTestId(testID).props.source].flat() as { uri: string; cacheKey?: string }[];

  it('lays the pages side by side in one horizontal, paging scroll', async () => {
    await render(<Turntable genial={{ angles: angles(100), avatar: '' }} width={400} />);
    const carousel = screen.getByTestId('turntable');
    expect(carousel.props.horizontal).toBe(true);
    expect(carousel.props.pagingEnabled).toBe(true);
    expect(StyleSheet.flatten(carousel.props.style).width).toBe(400);
    for (const [name] of NAMES) {
      const page = screen.getByTestId(`look-image-${name}`).parent!.parent!;
      expect(StyleSheet.flatten(page.parent!.props.style).width).toBe(400);
    }
  });

  it('gives every page its own picture: its own link and its own cache key', async () => {
    await render(<Turntable genial={{ angles: angles(100), avatar: '' }} width={400} />);
    const seen = NAMES.map(([name, file]) => {
      const [source] = sources(`look-image-${name}`);
      expect(source?.uri).toBe(link(100, file));
      expect(source?.cacheKey).toBe(`${file}.png`);
      return source?.uri;
    });
    expect(new Set(seen).size).toBe(4);
  });

  it('shows a dot for each picture and the name of the one on screen, and moves them with the swipe', async () => {
    await render(<Turntable genial={{ angles: angles(100), avatar: '' }} width={400} />);
    expect(screen.getAllByTestId(/^page-(current|other)$/)).toHaveLength(4);
    expect(screen.getByLabelText('Angle 1 of 4')).toBeTruthy();
    expect(screen.getByText('Front')).toBeTruthy();

    await fireEvent(screen.getByTestId('turntable'), 'momentumScrollEnd', {
      nativeEvent: { contentOffset: { x: 800, y: 0 } },
    });
    expect(screen.getByLabelText('Angle 3 of 4')).toBeTruthy();
    expect(screen.getByText('Side')).toBeTruthy();
  });

  it('opens the viewer on the picture that was tapped, each page there with its own picture too', async () => {
    await render(<Turntable genial={{ angles: angles(100), avatar: '' }} width={400} />);
    await fireEvent.press(screen.getByRole('button', { name: 'Side, open full screen' }));
    expect(screen.getByText('Side, 3 of 4')).toBeTruthy();
    for (const [name, file] of NAMES) {
      const [source] = sources(`zoom-image-${name}`);
      expect(source?.uri).toBe(link(100, file));
    }
  });

  it('keeps the page, and the pictures on screen, when the links are read again', async () => {
    const view = await render(
      <Turntable genial={{ angles: angles(100), avatar: '' }} width={400} />,
    );
    await fireEvent(screen.getByTestId('turntable'), 'momentumScrollEnd', {
      nativeEvent: { contentOffset: { x: 400, y: 0 } },
    });
    expect(screen.getByText('Full length')).toBeTruthy();

    await view.rerender(<Turntable genial={{ angles: angles(700), avatar: '' }} width={400} />);

    expect(screen.getByLabelText('Angle 2 of 4')).toBeTruthy();
    expect(screen.getByText('Full length')).toBeTruthy();
    // The new link is used, and the picture is still known by the same file.
    const [source] = sources('look-image-Full length');
    expect(source?.uri).toBe(link(700, 'bbbb'));
    expect(source?.cacheKey).toBe('bbbb.png');
  });

  it('keeps the viewer on its picture when the links are read again', async () => {
    const view = await render(
      <Turntable genial={{ angles: angles(100), avatar: '' }} width={400} />,
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Back, open full screen' }));
    await view.rerender(<Turntable genial={{ angles: angles(700), avatar: '' }} width={400} />);
    expect(screen.getByText('Back, 4 of 4')).toBeTruthy();
    expect(sources('zoom-image-Back')[0]?.uri).toBe(link(700, 'dddd'));
  });

  it('carries the picture the viewer ended on back to the carousel', async () => {
    await render(<Turntable genial={{ angles: angles(100), avatar: '' }} width={400} />);
    await fireEvent.press(screen.getByRole('button', { name: 'Front, open full screen' }));
    await fireEvent(screen.getByTestId('image-pager'), 'momentumScrollEnd', {
      nativeEvent: { contentOffset: { x: 3 * Dimensions.get('window').width, y: 0 } },
    });
    await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
    expect(screen.getByLabelText('Angle 4 of 4')).toBeTruthy();
    expect(screen.getByText('Back')).toBeTruthy();
  });
});
