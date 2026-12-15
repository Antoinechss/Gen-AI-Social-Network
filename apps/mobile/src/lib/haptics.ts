import * as Haptics from 'expo-haptics';

/**
 * The small taps the phone gives under the finger, the way iOS does. A phone without a
 * haptic engine (or a failure) just stays silent: nobody should ever see an error for one.
 */
function fire(run: () => Promise<void>): void {
  try {
    run().catch(() => undefined);
  } catch {
    // No haptics here.
  }
}

export const haptic = {
  /** Something was switched on: a like, a save, a follow. */
  tap: () => fire(() => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light)),
  /** A choice moved: a voice or look picked, a tab, something switched off. */
  select: () => fire(() => Haptics.selectionAsync()),
  /** A decision was made: "Use this look and voice". */
  success: () => fire(() => Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)),
};
