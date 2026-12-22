import { useEffect, useState } from "react";

/**
 * Seconds since the last successful update, once that is longer than `limitMs`.
 * Works from the clock, so it also notices requests that never return.
 */
export function useStale(updatedAt: number, limitMs: number): number | null {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);
  return updatedAt > 0 && now - updatedAt > limitMs ? Math.round((now - updatedAt) / 1000) : null;
}
