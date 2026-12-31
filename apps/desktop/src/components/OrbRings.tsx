import { useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { useReducedMotion, useWindowVisible } from "../services/useDisplay";
import { publishVoiceLevel } from "../services/voiceLevel";
import type { ReminderItem } from "../types/system";
import { HEX_PATH_HALO, HEX_PATH_TIMER } from "./AetherBrandMark";

const REOPEN_MS = 700;
/** Longer countdowns would leave an arc that seems frozen. */
export const MAX_ARC_SECONDS = 4 * 3600;

/** Remaining part (0–1) of the nearest countdown, or `null` when nothing is running. */
export function countdownShare(active: ReminderItem[], now: number): number | null {
  const next = active
    .filter((item) => item.due_at > now && item.due_at - item.created_at <= MAX_ARC_SECONDS)
    .sort((a, b) => a.due_at - b.due_at)[0];
  return next ? Math.min(1, (next.due_at - now) / Math.max(1, next.due_at - next.created_at)) : null;
}

/**
 * Two thin hexagonal rings around the Orb: one follows the real loudness of speech or the microphone, the
 * other shrinks with the nearest timer. Loudness goes straight to the DOM, without React renders,
 * and lights the whole Orb through `--orb-audio-level`.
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
  /** Size of the Orb, whose coordinates the rings share: pixels or a CSS length. */
  size: number | string;
}) {
  const ringRef = useRef<HTMLSpanElement | null>(null);
  const visible = useWindowVisible();
  const reducedMotion = useReducedMotion();
  const showLevel = audioActive && visible;
  const follow = showLevel && !reducedMotion && Boolean(transport.streamVoiceLevel);

  useEffect(() => {
    if (!follow) {
      return;
    }
    const controller = new AbortController();
    let retry: number | undefined;
    // The level comes about 16 times a second; frames in between are filled in, so the light never jumps.
    const orb = ringRef.current?.closest<HTMLElement>("[data-orb-light]") ?? null;
    let wanted = 0;
    let shown = 0;
    let frame = 0;
    const draw = () => {
      shown += (wanted - shown) * (wanted > shown ? 0.4 : 0.14);
      if (Math.abs(wanted - shown) > 0.003) {
        frame = window.requestAnimationFrame(draw);
      } else {
        shown = wanted;
        frame = 0;
      }
      orb?.style.setProperty("--orb-audio-level", shown.toFixed(3));
      const ring = ringRef.current;
      if (ring) {
        ring.style.transform = `scale(${(1.02 + shown * 0.13).toFixed(3)})`;
        ring.style.opacity = (0.3 + shown * 0.7).toFixed(2);
      }
    };
    const paint = (level: number) => {
      publishVoiceLevel(level);
      wanted = Math.min(1, Math.max(0, level));
      if (level > 0) {
        orb?.setAttribute("data-orb-light", "live");
      }
      frame ||= window.requestAnimationFrame(draw);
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
      window.cancelAnimationFrame(frame);
      orb?.setAttribute("data-orb-light", "");
      orb?.style.removeProperty("--orb-audio-level");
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
          className="absolute inset-0"
          style={{ transform: "scale(1.04)", opacity: 0.55 }}
        >
          <svg viewBox="-104 -104 208 208" fill="none" className="h-full w-full overflow-visible">
            <path d={HEX_PATH_HALO} stroke="var(--rim-1, #B492FF)" strokeWidth="2.6" />
          </svg>
        </span>
      )}
      {share !== null && (
        <svg
          data-testid="orb-timer-arc"
          data-share={share.toFixed(3)}
          viewBox="-104 -104 208 208"
          fill="none"
          className="orb-timer-arc absolute inset-0 h-full w-full overflow-visible"
        >
          <path
            d={HEX_PATH_TIMER}
            stroke="var(--rim-1, #B492FF)"
            strokeWidth="2.6"
            strokeLinecap="round"
            pathLength={1}
            strokeDasharray={`${share} 1`}
          />
        </svg>
      )}
    </span>
  );
}
