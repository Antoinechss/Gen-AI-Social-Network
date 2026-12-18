import { useContext } from 'react';
import { StyleSheet } from 'react-native';
import { SafeAreaInsetsContext } from 'react-native-safe-area-context';

import { useSound } from '@/lib/sound';
import { space, touchTarget } from '@/theme';

import { GlassButton } from './Glass';

const SIZE = 36;

/** Sound on or off, over a video: top right, under the feed's top bar. */
export function SoundButton() {
  const top = useContext(SafeAreaInsetsContext)?.top ?? 0;
  const muted = useSound((s) => s.muted);
  const toggle = useSound((s) => s.toggle);
  return (
    <GlassButton
      icon={muted ? 'volume-off' : 'volume'}
      iconSize={18}
      size={SIZE}
      accessibilityLabel={muted ? 'Turn sound on' : 'Turn sound off'}
      onPress={toggle}
      style={[styles.button, { top: top + space.xs + touchTarget + space.sm }]}
    />
  );
}

const styles = StyleSheet.create({
  button: {
    position: 'absolute',
    right: space.md + (touchTarget - SIZE) / 2,
  },
});
