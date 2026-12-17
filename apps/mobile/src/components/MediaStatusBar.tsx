import { useState } from 'react';
import { useIsFocused, useSegments } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

/** Screens that open as a sheet over the one underneath, which stays on show around them. */
const SHEETS = new Set(['comments', 'report', 'sign-in-prompt', 'auth']);

/**
 * Light status bar text, for a screen that is dark behind it (a video, a picture, the globe).
 * It applies while the screen is the one on show, a sheet over it included, and gives the
 * status bar back when another screen takes its place: a screen stays mounted underneath,
 * and light text left on a light screen could not be read.
 */
export function MediaStatusBar() {
  const focused = useIsFocused();
  const top: string = useSegments().at(-1) ?? '';
  const covered = !focused && SHEETS.has(top);
  // A sheet counts only over the screen that was on show when it opened.
  const [wasShowing, setWasShowing] = useState(focused);
  if (focused && !wasShowing) setWasShowing(true);
  if (!focused && !covered && wasShowing) setWasShowing(false);
  return focused || (covered && wasShowing) ? <StatusBar style="light" /> : null;
}
