import { Dimensions } from 'react-native';
import { fireEvent, render, screen } from '@testing-library/react-native';

import { LookViewer } from '@/components/spawn/LookViewer';

jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const LOOKS = [
  { id: 'a', image_url: 'http://127.0.0.1:4011/a.jpg' },
  { id: 'b', image_url: 'http://127.0.0.1:4011/b.jpg' },
  { id: 'c', image_url: 'http://127.0.0.1:4011/c.jpg' },
];

async function open(props: Partial<React.ComponentProps<typeof LookViewer>> = {}) {
  const onChoose = jest.fn();
  const onClose = jest.fn();
  const view = await render(
    <LookViewer
      looks={LOOKS}
      start={0}
      chosenId={null}
      onChoose={onChoose}
      onClose={onClose}
      {...props}
    />,
  );
  return { onChoose, onClose, ...view };
}

const swipeTo = (page: number) =>
  fireEvent(screen.getByTestId('look-pager'), 'momentumScrollEnd', {
    nativeEvent: { contentOffset: { x: page * Dimensions.get('window').width, y: 0 } },
  });

describe('LookViewer', () => {
  it('opens on the tapped look, with every look a swipe away', async () => {
    await open({ start: 1 });
    expect(screen.getByText('Look 2 of 3')).toBeTruthy();
    for (const name of ['Look 1', 'Look 2', 'Look 3']) {
      expect(screen.getByTestId(`zoom-image-${name}`)).toBeTruthy();
    }
    expect(screen.getByRole('button', { name: 'Choose look 2' })).toBeTruthy();
  });

  it('follows the swipe: the counter and the choose button name the look on screen', async () => {
    await open();
    await swipeTo(2);
    expect(screen.getByText('Look 3 of 3')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Choose look 3' })).toBeTruthy();
    await swipeTo(1);
    expect(screen.getByText('Look 2 of 3')).toBeTruthy();
  });

  it('chooses the look it shows', async () => {
    const { onChoose, onClose } = await open();
    await swipeTo(1);
    await fireEvent.press(screen.getByRole('button', { name: 'Choose look 2' }));
    expect(onChoose).toHaveBeenCalledWith('b');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('says which look is already chosen', async () => {
    await open({ chosenId: 'a' });
    expect(screen.getByRole('button', { name: 'Look 1 chosen' })).toBeTruthy();
  });

  it('closes to return to the pick screen', async () => {
    const { onClose } = await open();
    await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
