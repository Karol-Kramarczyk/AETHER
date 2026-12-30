import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useReducedMotion, useWindowVisible } from "../services/useDisplay";
import { onVoiceLevel } from "../services/voiceLevel";
import type { OrbFeeling } from "../services/slashCommands";
import type { OrbState } from "../types/system";

type EyeMood = "calm" | "focus" | "think" | "talk" | "happy" | "rest" | "worried" | "surprised";

/** How long an error shows, on the eyes and on its micro-pill. */
export const ERROR_MS = 6000;
const JOY_MS = 700;
const BLINK_MS = 400;
const GAZE_PX = 5;
/** The cursor is followed only this close to the Orb. */
const GAZE_RANGE_PX = 340;

const MOODS: Record<OrbState, EyeMood> = {
  sleeping: "rest",
  idle: "calm",
  listening: "focus",
  thinking: "think",
  planning: "think",
  executing: "think",
  speaking: "talk",
  awaiting_approval: "calm",
  paused: "calm",
  completed: "calm",
  error: "worried",
};

/** What `/mood` or a poke makes of the face while AETHER has nothing else to show. */
const FEELINGS: Record<OrbFeeling, EyeMood> = {
  happy: "happy",
  thinking: "think",
  surprised: "surprised",
  sleepy: "rest",
  worry: "worried",
  boop: "happy",
};

export interface OrbEyesProps {
  state: OrbState;
  /** Do Not Disturb or standby: the eyes rest whenever AETHER is not busy. */
  asleep?: boolean;
  hovered?: boolean;
  feeling?: OrbFeeling | null;
  /** Increment to blink in answer to a click. */
  pokes?: number;
}

/** Drawn for the left eye; the right one is its mirror image. */
const LEFT = {
  open: <rect x="-27.5" y="-17" width="17" height="34" rx="8.5" />,
  talk: <path d="M-26 5V-4a7 7 0 0 1 14 0V5Q-19 -1 -26 5Z" strokeWidth="5" strokeLinejoin="round" />,
  worried: <rect x="-27" y="-13" width="16" height="27" rx="8" transform="rotate(15 -19 0)" />,
};

export function OrbEyes({ state, asleep = false, hovered = false, feeling = null, pokes = 0 }: OrbEyesProps) {
  const id = useId().replace(/\W/g, "");
  const visible = useWindowVisible();
  const lively = !useReducedMotion() && visible;
  const gazeRef = useRef<HTMLSpanElement | null>(null);
  const lidRef = useRef<HTMLSpanElement | null>(null);
  const voiceRef = useRef<HTMLSpanElement | null>(null);
  const [joy, setJoy] = useState(false);
  const [calmedDown, setCalmedDown] = useState(false);

  const base = MOODS[state];
  const resting = asleep && base === "calm";
  const mood: EyeMood =
    feeling && base === "calm" ? FEELINGS[feeling] : joy && lively ? "happy" : resting ? "rest" : base === "worried" && calmedDown ? "calm" : base;

  const finished = state === "completed";
  useEffect(() => {
    if (!hovered && !finished) {
      return;
    }
    setJoy(true);
    const timer = window.setTimeout(() => setJoy(false), JOY_MS);
    return () => {
      window.clearTimeout(timer);
      setJoy(false);
    };
  }, [finished, hovered]);

  useEffect(() => {
    setCalmedDown(false);
    if (state !== "error") {
      return;
    }
    const timer = window.setTimeout(() => setCalmedDown(true), ERROR_MS);
    return () => window.clearTimeout(timer);
  }, [state]);

  const blinks = lively && mood !== "rest" && mood !== "happy";
  useEffect(() => {
    if (!blinks) {
      return;
    }
    let timer = 0;
    let open = 0;
    const blink = (times: 1 | 2) => {
      const lid = lidRef.current;
      if (lid) {
        lid.dataset.blink = String(times);
        open = window.setTimeout(() => delete lid.dataset.blink, BLINK_MS);
      }
    };
    const plan = () => {
      timer = window.setTimeout(() => {
        blink(Math.random() < 0.2 ? 2 : 1);
        plan();
      }, 4000 + Math.random() * 3000);
    };
    plan();
    return () => {
      window.clearTimeout(timer);
      window.clearTimeout(open);
      delete lidRef.current?.dataset.blink;
    };
  }, [blinks]);

  useEffect(() => {
    const lid = lidRef.current;
    if (!lively || pokes === 0 || !lid) {
      return;
    }
    lid.dataset.blink = "1";
    const timer = window.setTimeout(() => delete lid.dataset.blink, BLINK_MS);
    return () => window.clearTimeout(timer);
  }, [lively, pokes]);

  // The gaze eases towards the cursor and the loop ends as soon as it gets there.
  const follows = lively && mood !== "rest";
  useEffect(() => {
    if (!follows) {
      return;
    }
    const at = { x: 0, y: 0 };
    const goal = { x: 0, y: 0 };
    let cursor: { x: number; y: number } | null = null;
    let frame = 0;
    const step = () => {
      frame = 0;
      const eyes = gazeRef.current;
      if (!eyes) {
        return;
      }
      if (cursor) {
        const box = eyes.parentElement!.getBoundingClientRect();
        const dx = cursor.x - (box.left + box.width / 2);
        const dy = cursor.y - (box.top + box.height / 2);
        const distance = Math.hypot(dx, dy);
        const reach = distance > GAZE_RANGE_PX ? 0 : Math.min(GAZE_PX, distance / 12, box.width * 0.045);
        goal.x = distance ? (dx / distance) * reach : 0;
        goal.y = distance ? (dy / distance) * reach : 0;
        cursor = null;
      }
      at.x += (goal.x - at.x) * 0.16;
      at.y += (goal.y - at.y) * 0.16;
      const settled = Math.hypot(goal.x - at.x, goal.y - at.y) < 0.05;
      if (settled) {
        Object.assign(at, goal);
      }
      eyes.style.transform = `translate(${at.x.toFixed(2)}px, ${at.y.toFixed(2)}px)`;
      if (!settled) {
        frame = requestAnimationFrame(step);
      }
    };
    const wake = () => {
      frame ||= requestAnimationFrame(step);
    };
    const onMove = (e: PointerEvent) => {
      cursor = { x: e.clientX, y: e.clientY };
      wake();
    };
    const onLeave = () => {
      cursor = null;
      goal.x = 0;
      goal.y = 0;
      wake();
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    document.documentElement.addEventListener("pointerleave", onLeave);
    return () => {
      window.removeEventListener("pointermove", onMove);
      document.documentElement.removeEventListener("pointerleave", onLeave);
      cancelAnimationFrame(frame);
      gazeRef.current?.style.removeProperty("transform");
    };
  }, [follows]);

  const talking = lively && mood === "talk";
  useEffect(() => {
    if (!talking) {
      return;
    }
    const stop = onVoiceLevel((level) => {
      if (voiceRef.current) {
        voiceRef.current.style.transform = `translateY(${(-2.5 * level).toFixed(2)}%) scaleY(${(1 - 0.26 * level).toFixed(3)})`;
      }
    });
    return () => {
      stop();
      voiceRef.current?.style.removeProperty("transform");
    };
  }, [talking]);

  const pair = (shape: ReactNode) => (
    <>
      <g>{shape}</g>
      <g transform="scale(-1 1)">{shape}</g>
    </>
  );
  const glow = <ellipse cx="-19" rx="22" ry="30" fill={`url(#${id}glow)`} />;

  return (
    <span className="orb-eyes" data-testid="orb-eyes" data-mood={mood}>
      <span ref={gazeRef}>
        <span className="eye-mood">
          <span ref={lidRef} className="eye-lid">
            <span ref={voiceRef}>
              <svg viewBox="-100 -100 200 200">
                <defs>
                  <radialGradient id={`${id}glow`}>
                    <stop offset="0.3" stopColor="var(--eye-glow)" stopOpacity="0.42" />
                    <stop offset="1" stopColor="var(--eye-glow)" stopOpacity="0" />
                  </radialGradient>
                  <linearGradient id={`${id}pearl`} gradientUnits="userSpaceOnUse" x1="0" y1="-17" x2="0" y2="17">
                    <stop stopColor="var(--eye-shade)" />
                    <stop offset="0.45" stopColor="var(--eye-pearl)" />
                    <stop offset="1" stopColor="var(--eye-shade)" />
                  </linearGradient>
                </defs>
                {pair(glow)}
                <g fill={`url(#${id}pearl)`}>
                  <g className="eye-shape eye-open">
                    {pair(LEFT.open)}
                    <g className="eye-glint" fill="white">
                      <circle cx="-21.5" cy="-9.5" r="2.6" />
                      <circle cx="16.5" cy="-9.5" r="2.6" />
                    </g>
                  </g>
                  <g className="eye-shape eye-talk" stroke={`url(#${id}pearl)`}>{pair(LEFT.talk)}</g>
                  <g className="eye-shape eye-worried">{pair(LEFT.worried)}</g>
                </g>
                <g stroke="var(--eye-pearl)" strokeWidth="6.5" strokeLinecap="round">
                  <g className="eye-shape eye-happy">{pair(<path d="M-28.5 6Q-19 -15 -9.5 6" />)}</g>
                  <g className="eye-shape eye-rest">{pair(<path d="M-28.5 -2Q-19 10 -9.5 -2" />)}</g>
                </g>
              </svg>
            </span>
          </span>
        </span>
      </span>
    </span>
  );
}
