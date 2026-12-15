import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

/**
 * One of several screens kept side by side in the same place, one of them shown. The others
 * stay mounted (so they keep their scroll position, and their players and queries) but are
 * invisible, out of reach of touches and hidden from screen readers. Not `display: none`: a
 * list that is measured at nothing drops what it had on screen.
 */
export function Layer({ visible, children }: { visible: boolean; children: ReactNode }) {
  return (
    <View
      style={[StyleSheet.absoluteFill, !visible && styles.hidden]}
      pointerEvents={visible ? 'auto' : 'none'}
      accessibilityElementsHidden={!visible}
      importantForAccessibility={visible ? 'auto' : 'no-hide-descendants'}
    >
      {children}
    </View>
  );
}

const styles = StyleSheet.create({ hidden: { opacity: 0 } });
