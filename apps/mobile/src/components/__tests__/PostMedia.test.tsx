import { act, render, screen } from '@testing-library/react-native';

import { makePost } from '@/test/utils';

import { shouldPreload } from '../FeedPager';
import { PostMedia } from '../PostMedia';

let videoView: { onFirstFrameRender?: () => void } = {};
jest.mock('expo-video', () => ({
  useVideoPlayer: () => ({ play: jest.fn(), pause: jest.fn(), duration: 10 }),
  VideoView: (props: { onFirstFrameRender?: () => void }) => {
    videoView = props;
    return null;
  },
}));
jest.mock('expo', () => ({ ...jest.requireActual('expo'), useEventListener: jest.fn() }));

const video = makePost().media;

describe('PostMedia, video', () => {
  it('keeps the poster over the player until its first frame is drawn', async () => {
    await render(<PostMedia media={video} active={false} preload />);
    expect(screen.getByTestId('video-poster')).toBeTruthy();

    await act(async () => videoView.onFirstFrameRender?.());
    expect(screen.queryByTestId('video-poster')).toBeNull();
  });

  it('shows just the poster, with no player, while it is far away', async () => {
    videoView = {};
    await render(<PostMedia media={video} active={false} preload={false} />);
    expect(videoView.onFirstFrameRender).toBeUndefined();
    expect(screen.queryByTestId('video-poster')).toBeNull();
  });
});

describe('shouldPreload', () => {
  it('covers the post before, the post itself and the next two', () => {
    const near = [0, 1, 2, 3, 4, 5, 6].filter((index) => shouldPreload(index, 3));
    expect(near).toEqual([2, 3, 4, 5]);
  });
});
