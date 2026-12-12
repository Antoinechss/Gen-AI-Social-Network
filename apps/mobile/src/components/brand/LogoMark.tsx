import { View } from 'react-native';
import Svg, { Circle, G, Path, Rect } from 'react-native-svg';

import { colors } from '@/theme';

/**
 * The Genials logo: the genial's head, in magenta with dark glasses, on a navy soft square.
 * Drawn from assets/logo.svg (the same art as the app icon); change both together.
 */
export function LogoMark({ size = 88 }: { size?: number }) {
  return (
    // Decorative: the wordmark below it names the app.
    <View
      testID="logo-mark"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <Svg width={size} height={size} viewBox="0 0 1932 1932">
        <Rect width={1932} height={1932} rx={440} fill={colors.logo.navy} />
        <Path
          d="M1265 350 C1235 400 1190 448 1110 448 C1050 448 1000 430 900 430 C790 430 700 500 668 604 C540 650 470 750 470 880 V1020 A497.5 497.5 0 0 0 1465 1020 V880 C1465 750 1420 650 1335 605 L1330 560 C1345 480 1320 410 1265 350 Z"
          fill={colors.logo.pink}
        />
        <Path
          d="M1262 672 C1350 800 1360 1050 1250 1250 C1170 1400 1070 1490 960 1512 L967 1517 A497.5 497.5 0 0 0 1465 1020 V880 C1465 750 1420 650 1335 605 Z"
          fill={colors.logo.pinkShade}
        />
        <Path
          d="M1268 405 C1300 520 1250 610 1170 650 C1100 685 1000 690 905 640 L880 662 C930 700 990 725 1075 725 C1200 725 1310 660 1330 560 C1335 500 1320 440 1268 405 Z"
          fill={colors.logo.pinkShade}
        />
        <G
          fill="none"
          stroke={colors.logo.ink}
          strokeWidth={62}
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <Path d="M1265 350 C1235 400 1190 448 1110 448 C1050 448 1000 430 900 430 C790 430 700 500 668 604 C540 650 470 750 470 880 V1020 A497.5 497.5 0 0 0 1465 1020 V880 C1465 750 1420 650 1335 605" />
          <Path d="M1265 350 C1320 410 1345 480 1330 560 C1310 660 1200 725 1075 725 C990 725 930 700 880 662" />
          <Path d="M470 938 H560" />
          <Path d="M1375 938 H1465" />
          <Path d="M900 948 Q967 912 1033 948" />
        </G>
        <Circle cx={732} cy={988} r={185} fill={colors.logo.ink} />
        <Path d="M766.5 867.8A125 125 0 0 0 618.7 1040.8Z" fill={colors.logo.glint} />
        <Circle cx={1200} cy={988} r={185} fill={colors.logo.ink} />
        <Path d="M1234.5 867.8A125 125 0 0 0 1086.7 1040.8Z" fill={colors.logo.glint} />
      </Svg>
    </View>
  );
}
