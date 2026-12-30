import { useEffect, useState } from "react";

export function useMedia(query: string): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia?.(query).matches ?? false);
  useEffect(() => {
    const media = window.matchMedia?.(query);
    if (!media) {
      return;
    }
    const update = () => setMatches(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, [query]);
  return matches;
}

/** Seconds since something began, or `null` during the first moments, when nobody needs to be told. */
export function useElapsed(active: boolean, quietSeconds = 3): number | null {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    setSeconds(0);
    if (!active) {
      return;
    }
    const from = Date.now();
    const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - from) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [active]);
  return active && seconds >= quietSeconds ? seconds : null;
}

export const useReducedMotion = () => useMedia("(prefers-reduced-motion: reduce)");

export function useWindowVisible(): boolean {
  const [visible, setVisible] = useState(() => !document.hidden);
  useEffect(() => {
    const update = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);
  return visible;
}
