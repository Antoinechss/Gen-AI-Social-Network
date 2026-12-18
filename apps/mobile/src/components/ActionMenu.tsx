import { ActionSheetIOS, Modal, Platform, StyleSheet, View } from 'react-native';
import { create } from 'zustand';

import { colors, radius, space, touchTarget } from '@/theme';

import { Tap, Text } from './ui';

export interface MenuAction {
  label: string;
  /** Drawn in red: it removes or reports something. */
  destructive?: boolean;
  onPress: () => void;
}

interface MenuSpec {
  actions: MenuAction[];
  /** The menu went away, whether or not an action was chosen. */
  onClose?: () => void;
}

const useMenu = create<{ spec: MenuSpec | null }>()(() => ({ spec: null }));

/**
 * A short list of things to do with what was held: the system's own menu (action sheet) on an
 * iPhone, and the same list as a plain sheet from the bottom elsewhere (`ActionMenuHost`).
 */
export function showActionMenu(spec: MenuSpec): void {
  if (Platform.OS === 'ios') {
    const { actions, onClose } = spec;
    ActionSheetIOS.showActionSheetWithOptions(
      {
        options: [...actions.map((action) => action.label), 'Cancel'],
        cancelButtonIndex: actions.length,
        destructiveButtonIndex: actions.flatMap((action, i) => (action.destructive ? [i] : [])),
      },
      (index) => {
        actions[index]?.onPress();
        onClose?.();
      },
    );
    return;
  }
  useMenu.setState({ spec });
}

/** The sheet for platforms without a system menu: mounted once, over every screen. */
export function ActionMenuHost() {
  const spec = useMenu((s) => s.spec);
  if (!spec) return null;
  const close = () => {
    useMenu.setState({ spec: null });
    spec.onClose?.();
  };
  return (
    <Modal transparent animationType="fade" visible onRequestClose={close}>
      <Tap
        testID="action-menu-backdrop"
        accessibilityLabel="Close menu"
        accessibilityRole="button"
        pressedOpacity={1}
        pressedScale={1}
        onPress={close}
        style={styles.backdrop}
      >
        <View style={styles.sheet}>
          {spec.actions.map((action) => (
            <Tap
              key={action.label}
              accessibilityRole="button"
              onPress={() => {
                close();
                action.onPress();
              }}
              style={styles.row}
            >
              <Text variant="bodyStrong" tone={action.destructive ? 'danger' : 'primary'}>
                {action.label}
              </Text>
            </Tap>
          ))}
          <Tap accessibilityRole="button" onPress={close} style={[styles.row, styles.cancel]}>
            <Text variant="bodyStrong" tone="secondary">
              Cancel
            </Text>
          </Tap>
        </View>
      </Tap>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    justifyContent: 'flex-end',
    backgroundColor: colors.scrim,
    padding: space.md,
  },
  sheet: {
    borderRadius: radius.lg,
    overflow: 'hidden',
    backgroundColor: colors.bg.surface,
  },
  row: {
    minHeight: touchTarget + space.xs,
    justifyContent: 'center',
    paddingHorizontal: space.lg,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  cancel: { borderBottomWidth: 0 },
});
