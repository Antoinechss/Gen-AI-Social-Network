import Svg, { Defs, LinearGradient, Stop, Text as SvgText, TSpan } from 'react-native-svg';

import { colors, fonts } from '@/theme';

/** "GENiaL", gradient-filled, with "ia" in weight 500. */
export function Wordmark({ height = 26 }: { height?: number }) {
  const fontSize = height * 0.85;
  const width = fontSize * 3.9;
  return (
    <Svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      accessible
      accessibilityRole="header"
      accessibilityLabel="GENiaL"
    >
      <Defs>
        <LinearGradient id="genial-wordmark" x1="0" y1="0" x2="1" y2="1">
          <Stop offset="0" stopColor={colors.brand.gradientStart} />
          <Stop offset="1" stopColor={colors.brand.gradientEnd} />
        </LinearGradient>
      </Defs>
      <SvgText
        x="0"
        y={fontSize * 0.92}
        fontSize={fontSize}
        fontFamily={fonts.extraBold}
        fill="url(#genial-wordmark)"
      >
        GEN
        <TSpan fontFamily={fonts.medium}>ia</TSpan>L
      </SvgText>
    </Svg>
  );
}
