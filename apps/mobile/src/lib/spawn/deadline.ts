const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

const two = (n: number) => String(n).padStart(2, '0');

/**
 * "Choose before Sunday, 10:02", in the phone's own time. A spawn waits three days for its
 * pick, so the day's name is enough to say which.
 */
export function chooseBefore(expiresAt: string): string {
  const at = new Date(expiresAt);
  return `Choose before ${DAYS[at.getDay()]}, ${two(at.getHours())}:${two(at.getMinutes())}`;
}
