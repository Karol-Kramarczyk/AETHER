import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useReducedMotion, useWindowVisible } from "../services/useDisplay";
import { onVoiceLevel } from "../services/voiceLevel";
import type { OrbFeeling } from "../services/slashCommands";
import { EYE_ARC, EYE_ARC_CLOSED, EYE_CROSS } from "./AetherBrandMark";
import type { OrbVisualState } from "./orbVisual";

type EyeMood = "calm" | "listen" | "think" | "talk" | "happy" | "rest" | "worried" | "surprised" | "cross";

const JOY_MS = 700;
const BLINK_MS = 400;
const GAZE_PX = 5;
/** The cursor is followed only this close to the Orb. */
const GAZE_RANGE_PX = 340;

const MOODS: Record<OrbVisualState, EyeMood> = {
  muted: "calm",
  blocked: "cross",
  consent: "calm",
  listening: "listen",
  thinking: "think",
  speaking: "talk",
  success: "happy",
  focus: "calm",
  music: "happy",
  sleep: "rest",
  idle: "calm",
};
/** AETHER has nothing to show here, so the face is free for a feeling. */
const AT_EASE = new Set<OrbVisualState>(["focus", "music", "sleep", "idle"]);
/** Closed or drawn as lines: nothing to blink with. */
const LINES = new Set<EyeMood>(["happy", "rest", "cross"]);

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
  look: OrbVisualState;
  hovered?: boolean;
  feeling?: OrbFeeling | null;
  /** Increment to blink in answer to a click. */
  pokes?: number;
}

/** Distance of each eye from the middle of the face. */
const EYE_X = 30;
/** Drawn around the centre of the left eye; the right one is its mirror image. */
const LEFT = {
  open: <rect x="-8.5" y="-18" width="17" height="36" rx="8.5" />,
  talk: <path d="M-7 5V-4a7 7 0 0 1 14 0V5Q0 -1 -7 5Z" strokeWidth="5" strokeLinejoin="round" />,
  worried: <rect x="-8" y="-13" width="16" height="27" rx="8" transform="rotate(15)" />,
};

export function OrbEyes({ look, hovered = false, feeling = null, pokes = 0 }: OrbEyesProps) {
  const id = useId().replace(/\W/g, "");
  const visible = useWindowVisible();
  const lively = !useReducedMotion() && visible;
  const gazeRef = useRef<HTMLSpanElement | null>(null);
  const lidRef = useRef<HTMLSpanElement | null>(null);
  const voiceRef = useRef<HTMLSpanElement | null>(null);
  const [joy, setJoy] = useState(false);

  const mood: EyeMood =
    feeling && AT_EASE.has(look) ? FEELINGS[feeling] : joy && lively && look === "idle" ? "happy" : MOODS[look];

  useEffect(() => {
    if (!hovered) {
      return;
    }
    setJoy(true);
    const timer = window.setTimeout(() => setJoy(false), JOY_MS);
    return () => {
      window.clearTimeout(timer);
      setJoy(false);
    };
  }, [hovered]);

  // In time of focus the Orb does not draw attention with anything.
  const blinks = lively && look !== "focus" && !LINES.has(mood);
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

  // The gaze eases towards the cursor and the loop ends as soon as it gets there. A thinking Orb looks away.
  const follows = lively && look !== "focus" && mood !== "think" && mood !== "rest" && mood !== "cross";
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
      <g transform={`translate(${-EYE_X} 0)`}>{shape}</g>
      <g transform={`matrix(-1 0 0 1 ${EYE_X} 0)`}>{shape}</g>
    </>
  );

  return (
    <span className="orb-eyes" data-testid="orb-eyes" data-mood={mood}>
      <span ref={gazeRef} className="eye-gaze" data-follows={follows || undefined}>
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
                {pair(<ellipse className="eye-glow" rx="22" ry="31" fill={`url(#${id}glow)`} />)}
                <g fill={`url(#${id}pearl)`}>
                  <g className="eye-shape eye-open">
                    {pair(LEFT.open)}
                    <g className="eye-glint" fill="white">
                      <circle cx={-EYE_X - 2.5} cy="-10.5" r="2.6" />
                      <circle cx={EYE_X - 2.5} cy="-10.5" r="2.6" />
                    </g>
                  </g>
                  <g className="eye-shape eye-talk" stroke={`url(#${id}pearl)`}>{pair(LEFT.talk)}</g>
                  <g className="eye-shape eye-worried">{pair(LEFT.worried)}</g>
                </g>
                <g stroke="var(--eye-pearl)" strokeWidth="5.6" strokeLinecap="round">
                  <g className="eye-shape eye-happy">{pair(<path d={EYE_ARC} />)}</g>
                  <g className="eye-shape eye-rest">{pair(<path d={EYE_ARC_CLOSED} />)}</g>
                  <g className="eye-shape eye-cross">{pair(<path d={EYE_CROSS} />)}</g>
                </g>
              </svg>
            </span>
          </span>
        </span>
      </span>
    </span>
  );
}
