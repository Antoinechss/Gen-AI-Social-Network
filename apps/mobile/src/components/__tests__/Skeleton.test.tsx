import { render, screen } from '@testing-library/react-native';

import { usePrefersReducedMotion } from '@/theme/motion';

import { FeedSkeleton, GridSkeleton, ProfileSkeleton, RowsSkeleton } from '../Skeleton';

jest.mock('@/theme/motion', () => ({ usePrefersReducedMotion: jest.fn(() => false) }));

describe('skeletons', () => {
  it.each([
    ['feed', <FeedSkeleton key="f" />],
    ['grid', <GridSkeleton key="g" />],
    ['rows', <RowsSkeleton key="r" />],
    ['profile', <ProfileSkeleton key="p" />],
  ])('the %s one is announced once as loading', async (_name, element) => {
    await render(element);
    expect(screen.getAllByRole('progressbar')).toHaveLength(1);
    expect(screen.getByLabelText('Loading')).toBeTruthy();
  });

  it('stands still when the OS asks to reduce motion', async () => {
    jest.mocked(usePrefersReducedMotion).mockReturnValue(true);
    await render(<RowsSkeleton />);
    expect(screen.getByTestId('skeleton')).toHaveStyle({ opacity: 1 });
  });
});
