/**
 * Genials identity v0: the single source of truth for colours, gradient, radii,
 * spacing and type. Nothing outside src/theme may hardcode a colour (ESLint
 * enforces it).
 */

const ink = '#141414';
const white = '#FFFFFF';

export const colors = {
  brand: {
    /** Violet, electric blue, hot pink: decoration, and behind white icons (3:1). */
    gradientStart: '#7B2FF7',
    gradientMid: '#2F80FF',
    gradientEnd: '#FF3CAC',
    /** The same hues, deeper where needed, behind white text (4.5:1). */
    textGradientStart: '#7B2FF7',
    textGradientMid: '#1F6BE0',
    textGradientEnd: '#D6188A',
  },
  bg: {
    /** Non-video screens. */
    base: '#F5F4F1',
    /** Sheets, cards, inputs. */
    surface: white,
    /** Behind full-screen media. */
    media: '#000000',
    /** Dims the mosaic behind a form (`base`, see components/MosaicBackdrop.tsx). */
    veil: 'rgba(245,244,241,0.6)',
    /**
     * The panel a form sits on over that mosaic (`base`): every text tone keeps 4.5:1 even
     * over a black picture (checked in tokens.test.ts).
     */
    panel: 'rgba(245,244,241,0.96)',
  },
  text: {
    primary: ink,
    secondary: '#6A6A6A',
    /** Text and icons on a brand gradient. Text only on `textGradient`. */
    onGradient: white,
    /** On the primary (ink) button. */
    onInk: white,
    /** Over media, always above a scrim (see `scrim`). */
    onMedia: white,
    onMediaMuted: '#E6E6E6',
    danger: '#B3261E',
  },
  border: '#E6E4DF',
  /** The search field's fill: a light grey wash on the page, as the system's search bar. */
  fieldFill: '#ECEBE9',
  /** A field the voice filled in, until the person keeps or changes it. */
  highlight: {
    bg: '#F0E9FE',
    edge: '#7B2FF7',
  },
  chip: {
    bg: '#EAE8E3',
    text: ink,
  },
  /** Chips and buttons drawn over media. */
  mediaChip: {
    bg: 'rgba(0,0,0,0.55)',
    border: 'rgba(255,255,255,0.7)',
  },
  /**
   * The logo's own palette (assets/logo.svg). Only the logo art uses it: the app's UI stays
   * neutral and takes no accent from it.
   */
  logo: {
    navy: '#0E1530',
    pink: '#FF5094',
    pinkShade: '#C72E6E',
    ink: '#000000',
    glint: '#FFFFFF',
  },
  ink,
  danger: '#B3261E',
  /** The globe in space. Its land takes the brand gradient. */
  globe: {
    space: '#04030C',
    ocean: '#0D0B26',
    border: 'rgba(255,255,255,0.55)',
    /** One layer of the night's shadow; three overlap towards midnight. */
    night: 'rgba(0,0,8,0.23)',
    star: '#FFFFFF',
    /** The faint grid over the oceans. */
    graticule: 'rgba(110,160,255,0.2)',
    /** The glowing line where day turns to night. */
    terminator: 'rgba(255,120,220,0.75)',
    /** The wide, soft stroke under borders and coastlines. */
    glow: 'rgba(150,120,255,0.4)',
  },
  /** A genial's popularity score (components/popularity): its ring, its graph and its change. */
  popularity: {
    /** The empty part of the ring. */
    track: '#E9E7E2',
    /** "+4 this week" (4.5:1 on white and on the wash). */
    up: '#137333',
    down: '#B3261E',
    /** The faint brand wash behind the score card, top-left to bottom-right. */
    wash: ['rgba(123,47,247,0.10)', 'rgba(47,128,255,0.07)', 'rgba(255,60,172,0.10)'],
  },
  /**
   * The popularity tiers (lib/tiers): `arc` fills the ring, `glow` is the soft light around
   * the ring and the chip, `ink` is the tier's words (4.5:1 on white and on the chip).
   */
  tier: {
    rising: { arc: ['#2BD9C4', '#0FA596'], glow: 'rgba(20,184,166,0.45)', ink: '#0B7A70' },
    hot: { arc: ['#FFB13B', '#FF5A36'], glow: 'rgba(255,106,61,0.5)', ink: '#B5400F' },
    star: { arc: ['#A66BFF', '#2F80FF'], glow: 'rgba(123,47,247,0.45)', ink: '#5B21C8' },
    icon: { arc: ['#FFE38A', '#F2B705', '#C98A0B'], glow: 'rgba(242,183,5,0.6)', ink: '#8A5A00' },
  },
  /** The Icon tier's gold: its badge and the edge around an Icon's picture. */
  gold: {
    edge: ['#FFE9A6', '#E8A908', '#B8780A', '#F7D263'],
    badge: ['#FFF1C2', '#F7CF5A'],
    badgeInk: '#5C3D00',
    /** The faint gold behind the Icons row and the Hall of Icons. */
    wash: ['rgba(255,227,138,0.32)', 'rgba(255,255,255,0)', 'rgba(242,183,5,0.14)'],
    border: 'rgba(201,138,11,0.35)',
    /** The Icons page of For You: a gold light from the top, fading into the dark feed. */
    night: ['rgba(242,183,5,0.28)', 'rgba(242,183,5,0.06)', 'rgba(0,0,0,0)'],
  },
  /** Grid tiles and avatars while their image loads. */
  placeholder: '#D9D7D2',
  /** The grey shapes shown while a screen loads: on the light screens, and over dark media. */
  skeleton: {
    base: '#E3E1DC',
    onMedia: 'rgba(255,255,255,0.14)',
  },
  /**
   * Behind text drawn over media. At `scrimAlpha` black, white text keeps 4.5:1
   * even over a pure white frame (checked in tokens.test.ts).
   */
  scrim: 'rgba(0,0,0,0.6)',
  scrimClear: 'rgba(0,0,0,0)',
  /** Soft shadow under icons and counts drawn over media (bright frames). */
  mediaShadow: 'rgba(0,0,0,0.45)',
  /**
   * Buttons over media (components/Glass.tsx): the picture shows through, lightened by at most
   * 20% white, with a thin bright edge that is strongest at the top. `solid` is what they become
   * when Reduce Transparency is on (dark icon, 4.5:1).
   */
  glass: {
    lighten: 'rgba(255,255,255,0.18)',
    edge: 'rgba(255,255,255,0.35)',
    edgeTop: 'rgba(255,255,255,0.8)',
    pressed: 'rgba(255,255,255,0.16)',
    solid: '#F2F1EE',
    /** Behind the words and icon on glass. */
    shadow: 'rgba(0,0,0,0.65)',
  },
} as const;

export const scrimAlpha = 0.6;

const diagonal = { start: { x: 0, y: 0 }, end: { x: 1, y: 1 }, angle: 135 } as const;

/** Brand gradient, 135deg (top-left to bottom-right), for expo-linear-gradient and SVG. */
export const gradient = {
  colors: [colors.brand.gradientStart, colors.brand.gradientMid, colors.brand.gradientEnd] as const,
  ...diagonal,
} as const;

/** The brand gradient behind text (buttons with a label). */
export const textGradient = {
  colors: [
    colors.brand.textGradientStart,
    colors.brand.textGradientMid,
    colors.brand.textGradientEnd,
  ] as const,
  ...diagonal,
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
  /** A page's large title. */
  display: 34,
} as const;

/** Minimum touch target, in points. */
export const touchTarget = 44;

export const aiDotSize = 8;

/** The drag handle drawn at the top of a sheet. */
export const sheetGrabber = { width: 36, height: 5 } as const;

/** The gradient tile behind the icon of an empty or error state. */
export const stateIconSize = 56;

export const tokens = {
  colors,
  gradient,
  textGradient,
  radius,
  space,
  fonts,
  fontSize,
  touchTarget,
  aiDotSize,
  scrimAlpha,
  sheetGrabber,
} as const;
