import { useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import type { ReminderItem } from "../types/system";

const REOPEN_MS = 700;
/** Longer countdowns would leave an arc that seems frozen. */
const MAX_ARC_SECONDS = 4 * 3600;

function useMedia(query: string): boolean {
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

function useWindowVisible(): boolean {
  const [visible, setVisible] = useState(() => !document.hidden);
  useEffect(() => {
    const update = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);
  return visible;
}

/** Remaining part (0–1) of the nearest countdown, or `null` when nothing is running. */
export function countdownShare(active: ReminderItem[], now: number): number | null {
  const next = active
    .filter((item) => item.due_at > now && item.due_at - item.created_at <= MAX_ARC_SECONDS)
    .sort((a, b) => a.due_at - b.due_at)[0];
  return next ? Math.min(1, (next.due_at - now) / Math.max(1, next.due_at - next.created_at)) : null;
}

/**
 * Two thin rings around the sphere: one follows the real loudness of speech or the microphone, the
 * other shrinks with the nearest timer. Loudness goes straight to the DOM, without React renders.
 */
export function OrbRings({
  transport,
  audioActive,
  reminders,
  size,
}: {
  transport: AetherTransport;
  audioActive: boolean;
  reminders: ReminderItem[];
  /** Diameter of the sphere in pixels. */
  size: number;
}) {
  const ringRef = useRef<HTMLSpanElement | null>(null);
  const visible = useWindowVisible();
  const reducedMotion = useMedia("(prefers-reduced-motion: reduce)");
  const showLevel = audioActive && visible;
  const follow = showLevel && !reducedMotion && Boolean(transport.streamVoiceLevel);

  useEffect(() => {
    if (!follow) {
      return;
    }
    const controller = new AbortController();
    let retry: number | undefined;
    const paint = (level: number) => {
      const ring = ringRef.current;
      if (ring) {
        ring.style.transform = `scale(${(1.03 + level * 0.22).toFixed(3)})`;
        ring.style.opacity = (0.3 + level * 0.7).toFixed(2);
        ring.style.boxShadow = `0 0 ${Math.round(6 + level * 26)}px color-mix(in srgb, var(--color-accent) ${Math.round(25 + level * 65)}%, transparent)`;
      }
    };
    const open = async () => {
      try {
        await transport.streamVoiceLevel!((next) => paint(next.level), controller.signal);
      } catch {
        // Purely decorative: the text state of the Orb stays correct without it.
      }
      if (!controller.signal.aborted) {
        paint(0);
        retry = window.setTimeout(() => void open(), REOPEN_MS);
      }
    };
    void open();
    return () => {
      controller.abort();
      window.clearTimeout(retry);
    };
  }, [follow, transport]);

  const [now, setNow] = useState(() => Date.now() / 1000);
  const share = countdownShare(reminders, now);
  const counting = reminders.length > 0 && visible;
  useEffect(() => {
    if (!counting) {
      return;
    }
    setNow(Date.now() / 1000);
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(timer);
  }, [counting, reminders]);

  return (
    <span
      aria-hidden="true"
      className="pointer-events-none absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2"
      style={{ width: size, height: size }}
    >
      {showLevel && (
        <span
          ref={ringRef}
          data-testid="orb-audio-ring"
          data-live={follow}
          className="absolute inset-0 rounded-full border border-accent-soft transition-[transform,opacity,box-shadow] duration-75 ease-linear"
          style={{ transform: "scale(1.06)", opacity: 0.55, boxShadow: "0 0 12px color-mix(in srgb, var(--color-accent) 50%, transparent)" }}
        />
      )}
      {share !== null && (
        <svg
          data-testid="orb-timer-arc"
          data-share={share.toFixed(3)}
          viewBox="0 0 100 100"
          className="absolute inset-0 h-full w-full -rotate-90 overflow-visible"
        >
          <circle
            cx="50"
            cy="50"
            r="50"
            fill="none"
            stroke="var(--color-accent)"
            strokeWidth="1.8"
            strokeLinecap="round"
            pathLength={1}
            strokeDasharray={`${share} 1`}
            className="motion-safe:transition-[stroke-dasharray] motion-safe:duration-1000 motion-safe:ease-linear"
          />
        </svg>
      )}
    </span>
  );
}
