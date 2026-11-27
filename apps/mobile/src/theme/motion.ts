import { useReducedMotion } from 'react-native-reanimated';

/** Whether the user asked the OS to reduce motion (separate module so tests can stub it). */
export function usePrefersReducedMotion(): boolean {
  return useReducedMotion();
}
