import { Linking } from 'react-native';

/** The legal pages on the web, the only copy of them. Placeholders until they are published. */
export const TERMS_URL = 'https://genialsocial.app/terms';
export const PRIVACY_URL = 'https://genialsocial.app/privacy';

export const LEGAL_LINKS = [
  { label: 'Terms', url: TERMS_URL },
  { label: 'Privacy Policy', url: PRIVACY_URL },
] as const;

/** Opens one of them in the phone's browser. */
export function openLegal(url: string): void {
  void Linking.openURL(url).catch(() => undefined);
}
