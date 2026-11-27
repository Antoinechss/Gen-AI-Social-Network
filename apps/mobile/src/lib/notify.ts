import { Alert } from 'react-native';

import { errorMessage } from '@/api/errors';

/** Placeholder error surface until the design pass adds toasts. */
export function notifyError(error: unknown, title = 'Something went wrong'): void {
  Alert.alert(title, errorMessage(error));
}
