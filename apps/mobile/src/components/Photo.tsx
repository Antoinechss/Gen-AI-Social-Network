import { Image, type ImageProps } from 'expo-image';

import { stableKey } from '@/lib/useKeepLinksFresh';
import { usePrefersReducedMotion } from '@/theme/motion';

const FADE_MS = 180;

type PhotoProps = Omit<
  ImageProps,
  'source' | 'placeholder' | 'transition' | 'cachePolicy' | 'contentFit'
> & {
  uri: string;
  /** A smaller picture of the same thing (usually already cached) shown while `uri` loads. */
  placeholderUri?: string;
  fit?: 'cover' | 'contain';
  /** A short-lived private link (a look before it is public): kept in memory only, never on disk. */
  private?: boolean;
};

/**
 * Every picture in the app: kept in memory and on disk, faded in when it arrives (not under
 * reduced motion), and showing the thumbnail meanwhile when there is one. The box a screen
 * gives it is what it fills, so nothing moves when it lands.
 */
export function Photo({
  uri,
  placeholderUri,
  fit = 'cover',
  private: isPrivate,
  ...rest
}: PhotoProps) {
  const reduceMotion = usePrefersReducedMotion();
  return (
    <Image
      accessibilityIgnoresInvertColors
      {...rest}
      // A private link is replaced every few minutes: the picture is known by its file, so a
      // new link doesn't make the picture on screen load again.
      source={isPrivate ? { uri, cacheKey: stableKey(uri) } : { uri }}
      placeholder={placeholderUri ? { uri: placeholderUri } : undefined}
      placeholderContentFit={fit}
      contentFit={fit}
      cachePolicy={isPrivate ? 'memory' : 'memory-disk'}
      transition={reduceMotion ? 0 : { duration: FADE_MS, effect: 'cross-dissolve' }}
    />
  );
}
