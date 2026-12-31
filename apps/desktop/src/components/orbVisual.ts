import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { OrbState, ReminderItem } from "../types/system";

/** Everything the Orb can look like, the most important first: the first look that applies is shown. */
export const ORB_VISUALS = [
  "muted",
  "blocked",
  "consent",
  "listening",
  "thinking",
  "speaking",
  "success",
  "music",
  "focus",
  "sleep",
  "idle",
] as const;
export type OrbVisualState = (typeof ORB_VISUALS)[number];

/** A short answer to something that has just happened. It ends by itself and leaves the next look. */
export type OrbReaction = "blocked" | "success";
export const BLOCKED_MS = 1600;
export const SUCCESS_MS = 1200;

/** What is true at the moment, besides the state of the work itself. */
export interface OrbConditions {
  /** The microphone is off in Windows. */
  muted?: boolean;
  /** Do Not Disturb, also the automatic one, or time to work: see `isFocusTime`. */
  focus?: boolean;
  /** Another program plays: what the media pill under the Orb shows. */
  music?: boolean;
  /** Night, a long break from the computer or the "Hej AETHER" standby. */
  sleep?: boolean;
}

const BY_STATE: Partial<Record<OrbState, OrbVisualState>> = {
  awaiting_approval: "consent",
  listening: "listening",
  thinking: "thinking",
  planning: "thinking",
  executing: "thinking",
  speaking: "speaking",
  sleeping: "sleep",
};

export function resolveOrbVisual({
  state,
  reaction = null,
  muted,
  focus,
  music,
  sleep,
}: OrbConditions & { state: OrbState; reaction?: OrbReaction | null }): OrbVisualState {
  const applies = new Set<unknown>([
    BY_STATE[state],
    reaction,
    muted && "muted",
    focus && "focus",
    music && "music",
    sleep && "sleep",
  ]);
  return ORB_VISUALS.find((visual) => applies.has(visual)) ?? "idle";
}

/** The current look, including the short reactions to a finished task, a refusal or an error. */
export function useOrbVisual({
  errorMessage = null,
  ...conditions
}: OrbConditions & {
  state: OrbState;
  /** A new message means that something was refused or failed, also when no task was started. */
  errorMessage?: string | null;
}): OrbVisualState {
  const { state } = conditions;
  const [reaction, setReaction] = useState<{ kind: OrbReaction } | null>(null);
  // What was already there when the Orb appeared is old news.
  const before = useRef({ state, errorMessage });
  useLayoutEffect(() => {
    const { state: from, errorMessage: oldMessage } = before.current;
    before.current = { state, errorMessage };
    if ((state === "error" && from !== "error") || (errorMessage && errorMessage !== oldMessage)) {
      setReaction({ kind: "blocked" });
    } else if (state === "completed" && from !== "completed" && from !== "speaking") {
      // Speech covers a finished task, so after it the task only comes back into sight.
      setReaction({ kind: "success" });
    }
  }, [errorMessage, state]);
  useEffect(() => {
    if (!reaction) {
      return;
    }
    const timer = window.setTimeout(() => setReaction(null), reaction.kind === "blocked" ? BLOCKED_MS : SUCCESS_MS);
    return () => window.clearTimeout(timer);
  }, [reaction]);
  return resolveOrbVisual({ ...conditions, reaction: reaction?.kind });
}

/** The work phase of a pomodoro or a focus session; the backend names its timer "Skupienie". */
export function isFocusTime(active: ReminderItem[]): boolean {
  return active.some((item) => item.cycle?.phase === "work" || (item.kind === "timer" && /^Skupienie(:|$)/.test(item.text)));
}
