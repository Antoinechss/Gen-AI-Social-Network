import { fireEvent, render, screen } from '@testing-library/react-native';
import { Linking } from 'react-native';
import { router } from 'expo-router';

import MeScreen from '@/app/(tabs)/me';
import AboutScreen from '@/app/me/about';
import LicencesScreen from '@/app/legal/licences';
import { LICENCES } from '@/lib/legal';
import { createTestQueryClient, mockFetch, resetAuth, userSession, wrapperFor } from '@/test/utils';

jest.mock('expo-router', () => ({ router: { push: jest.fn() } }));

const dev = (value: boolean) => {
  (globalThis as unknown as { __DEV__: boolean }).__DEV__ = value;
};

async function renderWith(element: React.ReactElement) {
  mockFetch(() => ({
    body: {
      id: '3f8a1c2e-6b7d-4e9f-a1b2-c3d4e5f60718',
      username: 'sam_eats',
      created_at: '2026-11-02T09:14:00Z',
    },
  }));
  const Wrapper = wrapperFor(createTestQueryClient());
  await render(<Wrapper>{element}</Wrapper>);
}

beforeEach(() => {
  jest.clearAllMocks();
  resetAuth(userSession);
});
afterEach(() => dev(true));

describe('My account, signed in', () => {
  it('lists you, plans, settings, then About and legal, top to bottom', async () => {
    await renderWith(<MeScreen />);
    // Each one comes after the one before in the tree.
    const text = JSON.stringify(screen.toJSON());
    let from = 0;
    for (const label of [
      'Spawn a genial',
      'My genials',
      'Plans and Sparks',
      'Settings',
      'Blocked users',
      'Sign out',
      'Terms',
      'Privacy Policy',
      'About and legal',
    ]) {
      const at = text.indexOf(`"${label}"`, from);
      expect(at).toBeGreaterThanOrEqual(from);
      from = at;
    }
  });

  it('opens the terms and the privacy policy on the web', async () => {
    const open = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    await renderWith(<MeScreen />);
    await fireEvent.press(screen.getByText('Terms'));
    expect(open).toHaveBeenLastCalledWith('https://genialsocial.app/terms');
    await fireEvent.press(screen.getByText('Privacy Policy'));
    expect(open).toHaveBeenLastCalledWith('https://genialsocial.app/privacy');
    expect(router.push).not.toHaveBeenCalled();
  });

  it('offers a visitor both pages too', async () => {
    const open = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    resetAuth(null);
    await renderWith(<MeScreen />);
    await fireEvent.press(screen.getByRole('link', { name: 'Terms' }));
    expect(open).toHaveBeenLastCalledWith('https://genialsocial.app/terms');
    await fireEvent.press(screen.getByRole('link', { name: 'Privacy Policy' }));
    expect(open).toHaveBeenLastCalledWith('https://genialsocial.app/privacy');
  });

  it('has no slogan (the welcome screen and the empty feed keep it)', async () => {
    await renderWith(<MeScreen />);
    expect(screen.queryByText('GenY, GenZ, Genials')).toBeNull();
  });

  it('keeps the legal pages, account deletion and dev buttons out of the page', async () => {
    await renderWith(<MeScreen />);
    for (const label of [
      'Terms and privacy',
      'Licences',
      'Contact',
      'Delete account',
      'Reset onboarding (dev)',
      'Log out',
      'Explore',
    ]) {
      expect(screen.queryByText(label)).toBeNull();
    }
    expect(screen.queryByText('My suggestions')).toBeNull();
  });

  it('opens the spawn form, My genials and the sub-page', async () => {
    await renderWith(<MeScreen />);
    await fireEvent.press(screen.getByText('Spawn a genial'));
    expect(router.push).toHaveBeenLastCalledWith('/spawn-flow');
    await fireEvent.press(screen.getByText('My genials'));
    expect(router.push).toHaveBeenLastCalledWith('/genial');
    await fireEvent.press(screen.getByText('Plans and Sparks'));
    expect(router.push).toHaveBeenLastCalledWith('/plans');
    await fireEvent.press(screen.getByText('About and legal'));
    expect(router.push).toHaveBeenLastCalledWith('/me/about');
  });
});

describe('About and legal', () => {
  it('has the terms, licences, contact and account deletion, and the dev buttons in dev', async () => {
    await renderWith(<AboutScreen />);
    for (const label of ['Terms and privacy', 'Licences', 'Contact', 'Delete account']) {
      expect(screen.getByText(label)).toBeTruthy();
    }
    expect(screen.getByText('Reset onboarding (dev)')).toBeTruthy();
    await fireEvent.press(screen.getByText('Licences'));
    expect(router.push).toHaveBeenLastCalledWith('/legal/licences');
  });

  it('shows no dev button in a published build', async () => {
    dev(false);
    await renderWith(<AboutScreen />);
    expect(screen.queryByText('Reset onboarding (dev)')).toBeNull();
    expect(screen.queryByText('Add a mock genial (dev)')).toBeNull();
  });

  it('offers no account deletion to a visitor', async () => {
    resetAuth(null);
    await renderWith(<AboutScreen />);
    expect(screen.queryByText('Delete account')).toBeNull();
    expect(screen.getByText('Terms and privacy')).toBeTruthy();
  });
});

it('the licences page shows the credits', async () => {
  await render(<LicencesScreen />);
  for (const line of LICENCES) expect(screen.getByText(line)).toBeTruthy();
});
