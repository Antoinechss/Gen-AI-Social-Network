import { useContext } from 'react';
import { StyleSheet } from 'react-native';
import { SafeAreaInsetsContext } from 'react-native-safe-area-context';

import { useSound } from '@/lib/sound';
import { colors, radius, space, touchTarget } from '@/theme';

import { Icon } from './icons/Icon';
import { Tap } from './ui';

const SIZE = 32;

/** Sound on or off, over a video: top right, under the feed's top bar. */
export function SoundButton() {
  const top = useContext(SafeAreaInsetsContext)?.top ?? 0;
  const muted = useSound((s) => s.muted);
  const toggle = useSound((s) => s.toggle);
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={muted ? 'Turn sound on' : 'Turn sound off'}
      onPress={toggle}
      // 32pt to see, 44pt to touch.
      hitSlop={(touchTarget - SIZE) / 2}
      style={[styles.button, { top: top + space.xs + touchTarget + space.sm }]}
    >
      <Icon name={muted ? 'volume-off' : 'volume'} size={18} color={colors.text.onMedia} />
    </Tap>
  );
}

const styles = StyleSheet.create({
  button: {
    position: 'absolute',
    right: space.md + (touchTarget - SIZE) / 2,
    width: SIZE,
    height: SIZE,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.mediaChip.bg,
  },
});
