import { render } from '@testing-library/react-native';

import ActivityLayout from '@/app/(tabs)/activity/_layout';
import ExploreLayout from '@/app/(tabs)/explore/_layout';
import GenialLayout from '@/app/(tabs)/genial/_layout';
import MeLayout from '@/app/(tabs)/me/_layout';
import { colors } from '@/theme';

let stackOptions: Record<string, unknown> = {};
let screenTitle: string | undefined;
jest.mock('expo-router', () => ({
  Stack: Object.assign(
    (props: { screenOptions: Record<string, unknown>; children: React.ReactNode }) => {
      stackOptions = props.screenOptions;
      return props.children;
    },
    {
      Screen: ({ options }: { options: { title: string } }) => {
        screenTitle = options.title;
        return null;
      },
    },
  ),
}));

describe('the tabs with a header', () => {
  it.each([
    ['Explore', ExploreLayout],
    ['Activity', ActivityLayout],
    ['My genials', GenialLayout],
    ['My account', MeLayout],
  ])('%s has a large title that shrinks on scroll, in our colours', async (title, Layout) => {
    await render(<Layout />);
    expect(screenTitle).toBe(title);
    expect(stackOptions.headerLargeTitle).toBe(true);
    expect(stackOptions.headerLargeTitleShadowVisible).toBe(false);
    expect(stackOptions.headerLargeStyle).toEqual({ backgroundColor: colors.bg.base });
  });
});
