import { useEffect, useRef } from "react";

/** A single click waits this long for a second one, so a double click never flashes the bar. */
export const CLICK_DELAY_MS = 240;
/** A slower second click still counts; by then the bar is open and has to close again. */
const DOUBLE_CLICK_MS = 380;

interface OrbClicks {
  onToggle: () => void;
  onExpand: () => void;
  onBoop?: () => void;
}

/** Click opens the quick bar, double click the chat, Shift+click pokes the Orb. */
export function useOrbClicks(actions: OrbClicks) {
  const actionsRef = useRef(actions);
  actionsRef.current = actions;
  const timerRef = useRef(0);
  const lastRef = useRef(Number.NEGATIVE_INFINITY);
  const expandedRef = useRef(Number.NEGATIVE_INFINITY);
  useEffect(() => () => window.clearTimeout(timerRef.current), []);

  const expand = () => {
    window.clearTimeout(timerRef.current);
    const now = performance.now();
    // The page's own dblclick event reports the same two clicks once more.
    if (now - expandedRef.current > 500) {
      expandedRef.current = now;
      actionsRef.current.onExpand();
    }
  };
  const click = (shift: boolean) => {
    window.clearTimeout(timerRef.current);
    if (shift) {
      lastRef.current = Number.NEGATIVE_INFINITY;
      actionsRef.current.onBoop?.();
      return;
    }
    const now = performance.now();
    const second = now - lastRef.current < DOUBLE_CLICK_MS;
    lastRef.current = second ? Number.NEGATIVE_INFINITY : now;
    if (second) {
      expand();
    } else {
      timerRef.current = window.setTimeout(() => actionsRef.current.onToggle(), CLICK_DELAY_MS);
    }
  };
  return { click, expand };
}
