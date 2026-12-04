/**
 * Genials identity v0: the single source of truth for colours, gradient, radii,
 * spacing and type. Nothing outside src/theme may hardcode a colour (ESLint
 * enforces it).
 */

const ink = '#141414';
const white = '#FFFFFF';

export const colors = {
  brand: {
    gradientStart: '#FFD23F',
    gradientEnd: '#FF4D8D',
  },
  bg: {
    /** Non-video screens. */
    base: '#F5F4F1',
    /** Sheets, cards, inputs. */
    surface: white,
    /** Behind full-screen media. */
    media: '#000000',
  },
  text: {
    primary: ink,
    secondary: '#6A6A6A',
    /** On the brand gradient: always dark, never white. */
    onGradient: ink,
    /** On the primary (ink) button. */
    onInk: white,
    /** Over media, always above a scrim (see `scrim`). */
    onMedia: white,
    onMediaMuted: '#E6E6E6',
    danger: '#B3261E',
  },
  border: '#E6E4DF',
  chip: {
    bg: '#EAE8E3',
    text: ink,
  },
  /** Chips and buttons drawn over media. */
  mediaChip: {
    bg: 'rgba(0,0,0,0.55)',
    border: 'rgba(255,255,255,0.7)',
  },
  ink,
  danger: '#B3261E',
  /** Grid tiles and avatars while their image loads. */
  placeholder: '#D9D7D2',
  /**
   * Behind text drawn over media. At `scrimAlpha` black, white text keeps 4.5:1
   * even over a pure white frame (checked in tokens.test.ts).
   */
  scrim: 'rgba(0,0,0,0.6)',
  scrimClear: 'rgba(0,0,0,0)',
  /** Soft shadow under icons and counts drawn over media (bright frames). */
  mediaShadow: 'rgba(0,0,0,0.45)',
} as const;

export const scrimAlpha = 0.6;

/** Brand gradient, 135deg (top-left to bottom-right), for expo-linear-gradient and SVG. */
export const gradient = {
  colors: [colors.brand.gradientStart, colors.brand.gradientEnd] as const,
  start: { x: 0, y: 0 },
  end: { x: 1, y: 1 },
  angle: 135,
} as const;

/** Soft squares everywhere; the AI dot is the only circle. */
export const radius = {
  sm: 6,
  md: 12,
  lg: 20,
} as const;

export const space = {
  xxs: 2,
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
} as const;

/** Schibsted Grotesk families, as registered by `useAppFonts` (theme/fonts.ts). */
export const fonts = {
  regular: 'SchibstedGrotesk_400Regular',
  medium: 'SchibstedGrotesk_500Medium',
  bold: 'SchibstedGrotesk_700Bold',
  extraBold: 'SchibstedGrotesk_800ExtraBold',
} as const;

export const fontSize = {
  xs: 11,
  sm: 13,
  md: 15,
  lg: 17,
  xl: 20,
  xxl: 24,
} as const;

/** Minimum touch target, in points. */
export const touchTarget = 44;

export const aiDotSize = 8;

export const tokens = {
  colors,
  gradient,
  radius,
  space,
  fonts,
  fontSize,
  touchTarget,
  aiDotSize,
  scrimAlpha,
} as const;
