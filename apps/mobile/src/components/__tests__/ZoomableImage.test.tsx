import { fireEvent, render, screen } from '@testing-library/react-native';

import { ZoomableImage } from '@/components/spawn/ZoomableImage';
import { event, one, pair, send } from '@/test/gestures';

async function mount() {
  const onZoomChange = jest.fn();
  const onDismiss = jest.fn();
  await render(
    <ZoomableImage
      uri="http://127.0.0.1:4011/a.jpg"
      label="Look 1"
      active
      onZoomChange={onZoomChange}
      onDismiss={onDismiss}
    />,
  );
  const image = screen.getByTestId('zoom-image-Look 1');
  const frame = image.parent!;
  await fireEvent(frame, 'layout', { nativeEvent: { layout: { width: 300, height: 400 } } });
  return { onZoomChange, onDismiss, frame, image };
}

describe('ZoomableImage', () => {
  it('shows the picture whole, with its label, until it is pinched', async () => {
    const { onZoomChange } = await mount();
    expect(screen.getByLabelText('Look 1')).toBeTruthy();
    expect(onZoomChange).not.toHaveBeenCalled();
  });

  it('tells the pager when a pinch zooms the picture, and when it is whole again', async () => {
    const { onZoomChange, frame } = await mount();
    expect(frame.props.onStartShouldSetResponder(event(pair(50)))).toBe(true);
    await send(frame, 'responderGrant', event(pair(50)));
    await send(frame, 'responderMove', event(pair(50)));
    await send(frame, 'responderMove', event(pair(150)));
    expect(onZoomChange).toHaveBeenLastCalledWith(true);
    // Pinching back in and letting go snaps it whole.
    await send(frame, 'responderMove', event(pair(50)));
    await send(frame, 'responderRelease', event([]));
    expect(onZoomChange).toHaveBeenLastCalledWith(false);
  });

  it('leaves one finger to the pager while the picture is whole', async () => {
    const { frame } = await mount();
    expect(frame.props.onStartShouldSetResponder(event([pair(0)[0]!]))).toBe(false);
  });

  it('closes when the whole picture is swiped down far enough', async () => {
    const { onDismiss, frame } = await mount();
    await send(frame, 'responderGrant', event(one(100)));
    await send(frame, 'responderMove', event(one(300), { before: one(100), ms: 120 }));
    await send(frame, 'responderRelease', event(one(300), { before: one(100), down: false }));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('springs back when the swipe down is small and slow', async () => {
    const { onDismiss, frame } = await mount();
    await send(frame, 'responderGrant', event(one(100)));
    await send(frame, 'responderMove', event(one(130), { before: one(100), ms: 400 }));
    await send(frame, 'responderRelease', event(one(130), { before: one(100), down: false }));
    expect(onDismiss).not.toHaveBeenCalled();
  });
});
