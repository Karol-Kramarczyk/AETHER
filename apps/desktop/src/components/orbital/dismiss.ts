import type { NativeOrbAttention } from "../../services/tauriBridge";

/** The pointer may leave the Orb this far without closing anything. */
export const SAFE_ZONE_PX = 130;
/** Going away has to last, so a quick pass over the edge is ignored. */
export const AWAY_MS = 200;
/** A pointer that was far away from the start has to travel this far to mean "I am doing something else". */
const TRAVEL_PX = 150;
/** Opening a bar itself moves the focus and follows a key press; neither may close it. */
const GRACE_MS = 600;
const TYPED_SAMPLES = 2;

export const ATTENTION_POLL_MS = 100;
/** A bar with nothing more to say. */
export const LINGER_MS = 5000;
/** The same as `orbital-in` in the stylesheet: the bar leaves only after it has slid back. */
export const SLIDE_MS = 200;

export interface AttentionState {
  openedAt: number;
  start: NativeOrbAttention;
  last: NativeOrbAttention;
  near: boolean;
  awaySince: number | null;
  typed: number;
  foreground: number;
}

/** Smart Dismiss: decides from two samples whether the user turned to something else. */
export function watchAttention(
  previous: AttentionState | null,
  now: NativeOrbAttention,
  at: number
): { state: AttentionState; dismiss: boolean } {
  if (!previous) {
    const state = { openedAt: at, start: now, last: now, near: now.distance <= SAFE_ZONE_PX, awaySince: null, typed: 0, foreground: now.foreground_changes };
    return { state, dismiss: false };
  }
  const { last, start } = previous;
  const settling = at - previous.openedAt < GRACE_MS;
  const near = previous.near || now.distance <= SAFE_ZONE_PX;
  const away = now.distance > SAFE_ZONE_PX && (near || Math.hypot(now.x - start.x, now.y - start.y) > TRAVEL_PX);
  const awaySince = away ? (previous.awaySince ?? at) : null;
  const still = now.x === last.x && now.y === last.y;
  const key = now.last_input !== last.last_input && still && !now.button_down && !last.button_down;
  const typed = settling || !still || now.distance === 0 || !now.external ? 0 : previous.typed + (key ? 1 : 0);
  // Focus that comes to AETHER itself is not leaving the bar.
  const foreground = settling || !now.external ? now.foreground_changes : previous.foreground;
  const dismiss =
    (awaySince !== null && at - awaySince >= AWAY_MS) ||
    (now.button_down && !last.button_down && now.distance > 0) ||
    now.foreground_changes > foreground ||
    typed >= TYPED_SAMPLES;
  return { state: { ...previous, last: now, near, awaySince, typed, foreground }, dismiss };
}
