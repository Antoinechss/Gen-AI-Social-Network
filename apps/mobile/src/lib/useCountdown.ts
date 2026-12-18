import { useCallback, useEffect, useState } from 'react';

/** Whole seconds left until a moment, counting down once a second; `start(n)` sets it. */
export function useCountdown(initial = 0): { left: number; start: (seconds: number) => void } {
  const [endsAt, setEndsAt] = useState<number | null>(() =>
    initial > 0 ? Date.now() + initial * 1000 : null,
  );
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (endsAt === null) return;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [endsAt]);

  const start = useCallback((seconds: number) => {
    const at = Date.now() + seconds * 1000;
    setEndsAt(at);
    setNow(Date.now());
  }, []);

  const left = endsAt === null ? 0 : Math.max(0, Math.ceil((endsAt - now) / 1000));
  return { left, start };
}
