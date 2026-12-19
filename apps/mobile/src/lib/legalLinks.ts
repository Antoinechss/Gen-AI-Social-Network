import { Linking } from 'react-native';

/** The legal pages on the web. Placeholders until the pages are published there. */
export const TERMS_URL = 'https://genialsocial.app/terms';
export const PRIVACY_URL = 'https://genialsocial.app/privacy';

/** Opens one of them in the phone's browser. */
export function openLegal(url: string): void {
  void Linking.openURL(url).catch(() => undefined);
}
