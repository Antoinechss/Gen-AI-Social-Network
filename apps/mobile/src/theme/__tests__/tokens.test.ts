import { composite, contrastRatio, parseHex } from '../contrast';
import {
  colors,
  fonts,
  gradient,
  radius,
  scrimAlpha,
  textGradient,
  tokens,
  touchTarget,
} from '../tokens';

const AA = 4.5;
const hex = parseHex;
const WHITE = hex('#FFFFFF');
const BLACK = hex('#000000');

/** Every colour leaf in the tokens, flattened to `path: value`. */
function leaves(obj: object, prefix = ''): [string, string][] {
  return Object.entries(obj).flatMap(([key, value]) =>
    typeof value === 'string'
      ? [[`${prefix}${key}`, value] as [string, string]]
      : leaves(value as object, `${prefix}${key}.`),
  );
}

describe('tokens', () => {
  it('defines the Genials v0 palette', () => {
    expect(colors.brand).toEqual({
      gradientStart: '#7B2FF7',
      gradientMid: '#2F80FF',
      gradientEnd: '#FF3CAC',
      textGradientStart: '#7B2FF7',
      textGradientMid: '#1F6BE0',
      textGradientEnd: '#D6188A',
    });
    expect(colors.bg.base).toBe('#F5F4F1');
    expect(colors.bg.surface).toBe('#FFFFFF');
    expect(colors.text.primary).toBe('#141414');
    expect(colors.text.secondary).toBe('#6A6A6A');
    expect(colors.border).toBe('#E6E4DF');
    expect(colors.chip.bg).toBe('#EAE8E3');
  });

  it('uses only #RRGGBB or rgba() values', () => {
    for (const [path, value] of leaves(colors)) {
      expect([path, value]).toEqual([
        path,
        expect.stringMatching(/^(#[0-9A-F]{6}|rgba\(\d+,\d+,\d+,(0|1|0?\.\d+)\))$/),
      ]);
    }
  });

  it('defines the brand gradient at 135deg, top-left to bottom-right', () => {
    expect(gradient.colors).toEqual(['#7B2FF7', '#2F80FF', '#FF3CAC']);
    expect(textGradient.colors).toEqual(['#7B2FF7', '#1F6BE0', '#D6188A']);
    expect(textGradient.angle).toBe(135);
    expect(gradient.angle).toBe(135);
    expect(gradient.start).toEqual({ x: 0, y: 0 });
    expect(gradient.end).toEqual({ x: 1, y: 1 });
  });

  it('uses soft-square radii and 44pt touch targets', () => {
    expect(radius).toEqual({ sm: 6, md: 12, lg: 20 });
    expect(touchTarget).toBeGreaterThanOrEqual(44);
    expect(tokens.aiDotSize).toBe(8);
  });

  it('names the four Schibsted Grotesk weights', () => {
    expect(Object.values(fonts)).toEqual([
      'SchibstedGrotesk_400Regular',
      'SchibstedGrotesk_500Medium',
      'SchibstedGrotesk_700Bold',
      'SchibstedGrotesk_800ExtraBold',
    ]);
  });

  it('keeps the scrim string and its alpha in sync', () => {
    expect(colors.scrim).toBe(`rgba(0,0,0,${scrimAlpha})`);
  });
});

describe('contrast (WCAG AA, >= 4.5:1)', () => {
  it('keeps every form text on its panel over the darkest picture of the mosaic', () => {
    const layer = (value: string, under: [number, number, number]) => {
      const [r, g, b, alpha] = value.match(/[\d.]+/g)!.map(Number);
      return composite([r!, g!, b!], alpha!, under);
    };
    const behind = layer(colors.bg.panel, layer(colors.bg.veil, parseHex('#000000')));
    for (const text of [colors.text.primary, colors.text.secondary, colors.text.danger]) {
      expect(contrastRatio(parseHex(text), behind)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('computes known ratios', () => {
    expect(contrastRatio(WHITE, BLACK)).toBeCloseTo(21, 5);
    expect(contrastRatio(WHITE, WHITE)).toBeCloseTo(1, 5);
  });

  const pairs: [string, string, string][] = [
    ['text.primary on bg.base', colors.text.primary, colors.bg.base],
    ['text.primary on bg.surface', colors.text.primary, colors.bg.surface],
    ['text.secondary on bg.base', colors.text.secondary, colors.bg.base],
    ['text.secondary on bg.surface', colors.text.secondary, colors.bg.surface],
    ['text.secondary on fieldFill (search placeholder)', colors.text.secondary, colors.fieldFill],
    ['text.primary on fieldFill', colors.text.primary, colors.fieldFill],
    ['chip.text on chip.bg', colors.chip.text, colors.chip.bg],
    ['text.onInk on ink (primary button)', colors.text.onInk, colors.ink],
    ['text.onInk on danger (danger button)', colors.text.onInk, colors.danger],
    ['text.danger on bg.base', colors.text.danger, colors.bg.base],
    ['text.danger on bg.surface', colors.text.danger, colors.bg.surface],
    ['text.onGradient on text gradient start', colors.text.onGradient, textGradient.colors[0]],
    ['text.onGradient on text gradient middle', colors.text.onGradient, textGradient.colors[1]],
    ['text.onGradient on text gradient end', colors.text.onGradient, textGradient.colors[2]],
    ['text.onMedia on bg.media', colors.text.onMedia, colors.bg.media],
    ['text.onMediaMuted on bg.media', colors.text.onMediaMuted, colors.bg.media],
  ];

  it.each(pairs)('%s', (_name, fg, bg) => {
    expect(contrastRatio(hex(fg), hex(bg))).toBeGreaterThanOrEqual(AA);
  });

  it.each(gradient.colors)('keeps icons on the bright gradient at 3:1 (%s)', (stop) => {
    expect(contrastRatio(hex(colors.text.onGradient), hex(stop))).toBeGreaterThanOrEqual(3);
  });

  /** What a point between two stops looks like: interpolated channel by channel. */
  const between = (a: string, b: string) => composite(hex(b), 0.5, hex(a));

  it('keeps white text at AA halfway between the text gradient stops too', () => {
    const [start, mid, end] = textGradient.colors;
    for (const point of [between(start, mid), between(mid, end)]) {
      expect(contrastRatio(WHITE, point)).toBeGreaterThanOrEqual(AA);
    }
  });

  it('keeps media text at AA over the scrim, even on a pure white frame', () => {
    const worstCase = composite(BLACK, scrimAlpha, WHITE);
    expect(contrastRatio(hex(colors.text.onMedia), worstCase)).toBeGreaterThanOrEqual(AA);
    expect(contrastRatio(hex(colors.text.onMediaMuted), worstCase)).toBeGreaterThanOrEqual(AA);
  });

  it('keeps media chips at AA on a pure white frame', () => {
    const alpha = Number(/,([\d.]+)\)$/.exec(colors.mediaChip.bg)?.[1]);
    const worstCase = composite(BLACK, alpha, WHITE);
    expect(contrastRatio(hex(colors.text.onMedia), worstCase)).toBeGreaterThanOrEqual(AA);
  });

  it('keeps the words on a highlighted field readable', () => {
    const bg = hex(colors.highlight.bg);
    for (const text of [colors.text.primary, colors.text.secondary]) {
      expect(contrastRatio(hex(text), bg)).toBeGreaterThanOrEqual(AA);
    }
  });
});
