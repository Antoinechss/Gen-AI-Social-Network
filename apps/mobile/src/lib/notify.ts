import { Alert } from 'react-native';
import { router } from 'expo-router';

import { ApiError, errorMessage } from '@/api/errors';

import { dateTime } from './time';

/** Placeholder error surface until the design pass adds toasts. */
export function notifyError(error: unknown, title = 'Something went wrong'): void {
  Alert.alert(title, errorMessage(error));
}

/** A muted or banned account: say so, until when, and lead to the reasons. */
export function notifyRestricted(error: unknown): void {
  const until = error instanceof ApiError ? error.problem?.until : undefined;
  const message = until
    ? `${errorMessage(error)}\nMuted until ${dateTime(until)}.`
    : errorMessage(error);
  Alert.alert('Not allowed', message, [
    { text: 'Close', style: 'cancel' },
    { text: 'See why', onPress: () => router.push('/me/restrictions') },
  ]);
}
