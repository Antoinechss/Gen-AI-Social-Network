import { act, fireEvent, render, screen } from '@testing-library/react-native';
import * as Haptics from 'expo-haptics';
import { router } from 'expo-router';

import { HOLD_MS, ratioOf, usePreview } from '@/lib/preview';
import { createTestQueryClient, makePost, wrapperFor } from '@/test/utils';

import { PostGrid } from '../PostGrid';
import { PostPreview, PREVIEW_SPRING } from '../PostPreview';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));
jest.mock('react-native/Libraries/Utilities/useWindowDimensions', () => ({
  __esModule: true,
  default: () => ({ width: 390, height: 844, scale: 3, fontScale: 1 }),
}));

const post = makePost({ caption: 'Five lunches, one hour.' });
const tile = () => screen.getByRole('button', { name: /Video: Five lunches/ });

async function show() {
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(
    <Wrapper>
      <PostGrid posts={[post]} source="other" />
      <PostPreview />
    </Wrapper>,
  );
}

beforeEach(() => {
  jest.clearAllMocks();
  usePreview.getState().close();
});

describe('holding a grid tile', () => {
  it('zooms in without bouncing', () => {
    const { mass, stiffness, damping } = PREVIEW_SPRING;
    const ratio = damping / (2 * Math.sqrt(stiffness * mass));
    expect(ratio).toBeGreaterThanOrEqual(0.85);
    expect(ratio).toBeLessThanOrEqual(0.9);
  });

  it('waits a moment before it shows anything', () => {
    expect(HOLD_MS).toBeGreaterThan(200);
    expect(HOLD_MS).toBeLessThan(600);
  });

  it('shows its post while the finger is down, and closes when it lifts', async () => {
    await show();
    expect(screen.queryByTestId('post-preview', { includeHiddenElements: true })).toBeNull();

    await fireEvent(tile(), 'longPress');
    expect(screen.getByTestId('post-preview', { includeHiddenElements: true })).toBeTruthy();
    expect(Haptics.impactAsync).toHaveBeenCalledTimes(1);

    await fireEvent(tile(), 'pressOut');
    expect(usePreview.getState().post).toBeNull();
  });

  it('still opens the post on a tap, and shows no preview', async () => {
    await show();
    await fireEvent.press(tile());
    await fireEvent(tile(), 'pressOut');
    expect(router.push).toHaveBeenCalledTimes(1);
    expect(usePreview.getState().post).toBeNull();
  });
});

describe('the preview', () => {
  const showing = () => ({ includeHiddenElements: true });

  it('says who made it, what it says, and that it is AI-generated', async () => {
    await render(<PostPreview />);
    await act(async () => usePreview.getState().open(post));
    expect(screen.getByText('@nova_chef', showing())).toBeTruthy();
    expect(screen.getByText('Five lunches, one hour.', showing())).toBeTruthy();
    expect(screen.getByText('AI-generated', showing())).toBeTruthy();
    expect(screen.getByText('10', showing())).toBeTruthy();
  });

  it('takes no touches and stays out of the way of screen readers', async () => {
    await render(<PostPreview />);
    await act(async () => usePreview.getState().open(post));
    const view = screen.getByTestId('post-preview', showing());
    expect(view.props.pointerEvents).toBe('none');
    expect(view.props.accessibilityElementsHidden).toBe(true);
  });
});

describe('ratioOf', () => {
  it('reads width:height, and takes a portrait for what it cannot read', () => {
    expect(ratioOf('9:16')).toBeCloseTo(0.5625);
    expect(ratioOf('4:5')).toBeCloseTo(0.8);
    expect(ratioOf('16:9')).toBeCloseTo(1.777, 2);
    expect(ratioOf('wide')).toBe(0.8);
    expect(ratioOf('0:0')).toBe(0.8);
  });
});
