import { useEffect, useState, type ComponentProps } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withTiming,
} from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';

import { usePrefersReducedMotion } from '@/theme/motion';

import { Text } from './ui';

/** How long a digit takes to roll to the next. */
export const ROLL_MS = 260;

type TextProps = Omit<ComponentProps<typeof Text>, 'children'>;

/**
 * A number (or a short count like "1.8K") whose digits roll when it changes: only the digits
 * that changed move, up when they grow and down when they shrink. Nothing moves when it first
 * shows, or under reduced motion. The digits are lined up from the right, so "99" to "100" keeps
 * the units where they were.
 */
export function RollingText({ value, ...textProps }: { value: string } & TextProps) {
  const reduceMotion = usePrefersReducedMotion();
  const chars = [...value];
  return (
    <View style={styles.row} accessible={false}>
      {chars.map((char, i) => (
        <Slot key={chars.length - i} char={char} animate={!reduceMotion} textProps={textProps} />
      ))}
    </View>
  );
}

interface Roll {
  id: number;
  from: string;
  to: string;
  /** 1 when the digit grew: the old one leaves upwards. */
  dir: 1 | -1;
}

function Slot({
  char,
  animate,
  textProps,
}: {
  char: string;
  animate: boolean;
  textProps: TextProps;
}) {
  const [height, setHeight] = useState(0);
  const [seen, setSeen] = useState(char);
  const [roll, setRoll] = useState<Roll | null>(null);
  if (char !== seen) {
    setSeen(char);
    const digits = /^\d$/.test(seen) && /^\d$/.test(char);
    if (animate && height > 0 && digits) {
      setRoll({
        id: (roll?.id ?? 0) + 1,
        from: seen,
        to: char,
        dir: Number(char) > Number(seen) ? 1 : -1,
      });
    } else if (roll) {
      setRoll(null);
    }
  }
  return (
    <View style={styles.slot}>
      {/* In the flow: sets the slot's size, and shows the digit when nothing is rolling. */}
      <Text
        {...textProps}
        onLayout={(event) => setHeight(event.nativeEvent.layout.height)}
        style={[textProps.style, roll ? styles.hidden : undefined]}
      >
        {char}
      </Text>
      {roll ? (
        <Rolling
          key={roll.id}
          roll={roll}
          height={height}
          textProps={textProps}
          onDone={() => setRoll(null)}
        />
      ) : null}
    </View>
  );
}

function Rolling({
  roll,
  height,
  textProps,
  onDone,
}: {
  roll: Roll;
  height: number;
  textProps: TextProps;
  onDone: () => void;
}) {
  const progress = useSharedValue(0);
  useEffect(() => {
    progress.set(
      withTiming(1, { duration: ROLL_MS, easing: Easing.out(Easing.cubic) }, (done) => {
        if (done) scheduleOnRN(onDone);
      }),
    );
  }, [progress, onDone]);
  const leaving = useAnimatedStyle(() => ({
    transform: [{ translateY: -roll.dir * height * progress.value }],
  }));
  const arriving = useAnimatedStyle(() => ({
    transform: [{ translateY: roll.dir * height * (1 - progress.value) }],
  }));
  return (
    <View testID="rolling" pointerEvents="none" style={styles.clip}>
      <Animated.View style={[styles.layer, leaving]}>
        <Text {...textProps}>{roll.from}</Text>
      </Animated.View>
      <Animated.View style={[styles.layer, arriving]}>
        <Text {...textProps}>{roll.to}</Text>
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center' },
  slot: { overflow: 'hidden' },
  hidden: { opacity: 0 },
  clip: { ...StyleSheet.absoluteFill, overflow: 'hidden' },
  layer: { ...StyleSheet.absoluteFill, alignItems: 'center' },
});
