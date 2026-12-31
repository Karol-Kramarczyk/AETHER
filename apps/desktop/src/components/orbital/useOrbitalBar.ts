import { useCallback, useEffect, useRef, useState } from "react";
import { getNativeOrbAttention } from "../../services/tauriBridge";
import type { OrbitalWidget } from "../../types/system";
import { ATTENTION_POLL_MS, LINGER_MS, SLIDE_MS, watchAttention, type AttentionState } from "./dismiss";

export interface OrbitalRequest {
  /** Every new key slides a bar out once. */
  key: string;
  widget: OrbitalWidget;
}

const isLive = (widget: OrbitalWidget) => widget.kind === "task_progress";

/** Decides which bar is out: a new request opens it, Smart Dismiss or silence closes it. */
export function useOrbitalBar(requests: OrbitalRequest[], { native, hovered }: { native: boolean; hovered: boolean }) {
  const [bar, setBar] = useState<OrbitalRequest | null>(null);
  const [closing, setClosing] = useState(false);
  const [held, setHeld] = useState(false);
  /** Changes with every use of the bar and starts the five seconds again. */
  const [used, setUsed] = useState(0);
  // What ended before the Orb appeared is old news.
  const seen = useRef<Set<string> | null>(null);
  seen.current ??= new Set(requests.filter((item) => !isLive(item.widget)).map((item) => item.key));
  const locked = held || hovered;
  const lockedRef = useRef(locked);
  lockedRef.current = locked;

  const key = bar?.key ?? null;
  const current = requests.find((item) => item.key === key);
  const shape = JSON.stringify(requests);
  useEffect(() => {
    const fresh = requests.find((item) => !seen.current!.has(item.key));
    if (fresh) {
      requests.forEach((item) => seen.current!.add(item.key));
      setClosing(false);
      setBar(fresh);
      return;
    }
    // The same bar with newer content, e.g. the next step.
    setBar((prev) => (prev && requests.find((item) => item.key === prev.key)) || prev);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `shape` stands for `requests`
  }, [shape]);

  const dismiss = useCallback(() => setClosing(true), []);

  useEffect(() => {
    if (!closing) {
      return;
    }
    const timer = window.setTimeout(() => {
      setBar(null);
      setClosing(false);
      setHeld(false);
    }, SLIDE_MS);
    return () => window.clearTimeout(timer);
  }, [closing]);

  const working = Boolean(current && isLive(current.widget));
  useEffect(() => {
    if (!key || locked || working) {
      return;
    }
    const timer = window.setTimeout(dismiss, LINGER_MS);
    return () => window.clearTimeout(timer);
  }, [dismiss, key, locked, used, working]);

  // Only while a bar is out does anything look at the pointer.
  useEffect(() => {
    if (!native || !key) {
      return;
    }
    let state: AttentionState | null = null;
    let busy = false;
    let stopped = false;
    const timer = window.setInterval(async () => {
      if (busy) {
        return;
      }
      busy = true;
      const sample = await getNativeOrbAttention().catch(() => null);
      busy = false;
      if (!sample || stopped) {
        return;
      }
      const next = watchAttention(state, sample, performance.now());
      state = next.state;
      if (next.dismiss && !lockedRef.current) {
        dismiss();
      }
    }, ATTENTION_POLL_MS);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [dismiss, key, native]);

  return { bar, closing, finished: bar !== null && !working, dismiss, hold: setHeld, use: useCallback(() => setUsed((prev) => prev + 1), []) };
}
