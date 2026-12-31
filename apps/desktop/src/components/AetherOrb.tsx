import { useId, useState, type CSSProperties, type ReactNode } from "react";
import type { OrbState } from "../types/system";
import { OrbEyes, type OrbEyesProps } from "./OrbEyes";

type OrbMotion = "idle" | "listening" | "speaking" | "working" | "still";

interface OrbPalette {
  color: string;
  text: string;
  motion: OrbMotion;
}

const working: OrbPalette = {
  color: "color-mix(in srgb, var(--accent-secondary) 55%, var(--accent-pale))",
  text: "text-accent-pale",
  motion: "working",
};

export const STATE_PALETTES: Record<OrbState, OrbPalette> = {
  sleeping: { color: "var(--text-muted)", text: "text-muted", motion: "still" },
  idle: { color: "var(--accent)", text: "text-fg/75", motion: "idle" },
  listening: { color: "var(--accent)", text: "text-accent-pale", motion: "listening" },
  thinking: working,
  planning: working,
  executing: working,
  speaking: { color: "var(--accent)", text: "text-accent-pale", motion: "speaking" },
  awaiting_approval: { color: "var(--warn)", text: "text-warn-text", motion: "still" },
  paused: { color: "var(--info)", text: "text-info-text", motion: "still" },
  completed: { color: "var(--ok)", text: "text-ok-text", motion: "idle" },
  error: { color: "var(--danger)", text: "text-danger-text", motion: "still" },
};

/** Everything about the eyes except the state; `null` when they are switched off. */
export type OrbEyesOptions = Omit<OrbEyesProps, "state"> | null;

const gyro = (tilt: string, radius: number, dash: string) => (
  <span className="orb-gyro" style={{ transform: tilt }}>
    <svg viewBox="-100 -100 200 200">
      <circle r={radius} strokeWidth="1" strokeOpacity="0.35" />
      <circle r={radius} strokeWidth="3" strokeLinecap="round" pathLength="360" strokeDasharray={dash} />
    </svg>
  </span>
);

/** The sphere of smoked glass. CSS decides by `data-orb-motion` which layers are seen and which move. */
export function OrbGeometry({
  state,
  eyes = {},
  sleepy = false,
  coinflip = false,
}: {
  state: OrbState;
  eyes?: OrbEyesOptions;
  sleepy?: boolean;
  coinflip?: boolean;
}) {
  const id = useId().replace(/\W/g, "");
  const { color, motion } = STATE_PALETTES[state];
  return (
    <span
      aria-hidden="true"
      data-testid="orb-geometry"
      data-orb-motion={motion}
      data-orb-sleepy={sleepy && state === "idle" ? "true" : undefined}
      className={`aether-orb ${eyes?.feeling === "boop" ? "orb-boop" : ""} ${coinflip ? "orb-coinflip" : ""}`}
      style={{ "--orb": color } as CSSProperties}
    >
      <span className="orb-aura" />
      <span className="orb-glass" />
      <span className="orb-depth" />
      {gyro("rotateZ(-24deg) rotateX(70deg)", 76, "110 250")}
      {gyro("rotateZ(38deg) rotateX(66deg)", 70, "70 290")}
      {gyro("rotateZ(94deg) rotateX(72deg)", 64, "90 270")}
      <span className="orb-halo" />

      {eyes && <OrbEyes state={state} {...eyes} />}

      <svg data-testid="orb-reflections" viewBox="-100 -100 200 200">
        <defs>
          <linearGradient id={`${id}rim`} x1="0.2" y1="0" x2="0.8" y2="1">
            <stop stopColor="white" stopOpacity="0.75" />
            <stop offset="0.35" stopColor="white" stopOpacity="0.1" />
            <stop offset="0.65" stopColor="var(--orb)" stopOpacity="0.15" />
            <stop offset="1" stopColor="var(--orb)" stopOpacity="0.9" />
          </linearGradient>
          <linearGradient id={`${id}arc`} x1="0" y1="1" x2="1" y2="0">
            <stop stopColor="white" stopOpacity="0" />
            <stop offset="0.5" stopColor="white" stopOpacity="0.8" />
            <stop offset="1" stopColor="white" stopOpacity="0" />
          </linearGradient>
          <radialGradient id={`${id}sheen`} cx="0.45" cy="0.25" r="0.75">
            <stop stopColor="white" stopOpacity="0.22" />
            <stop offset="0.6" stopColor="white" stopOpacity="0.07" />
            <stop offset="1" stopColor="white" stopOpacity="0" />
          </radialGradient>
        </defs>
        <ellipse cx="-4" cy="-34" rx="74" ry="48" transform="rotate(-10)" fill={`url(#${id}sheen)`} />
        <path d="M-68 -38A78 78 0 0 1 26 -74A104 104 0 0 0 -68 -38Z" fill={`url(#${id}arc)`} />
        <path d="M-76 -14A77 77 0 0 1 -73 -25" stroke="white" strokeOpacity="0.5" strokeWidth="3" strokeLinecap="round" />
        <path d="M38 67A77 77 0 0 0 70 32" stroke="white" strokeOpacity="0.3" strokeWidth="2.5" strokeLinecap="round" />
        <circle r="86" stroke="white" strokeOpacity="0.07" strokeWidth="4" />
        <circle r="91" stroke={`url(#${id}rim)`} strokeWidth="2" />
      </svg>
    </span>
  );
}

interface AetherOrbProps {
  state: OrbState;
  label: string;
  /** Audio and timer rings drawn around the sphere, for the given diameter. */
  rings?: (size: string) => ReactNode;
  eyes?: OrbEyesOptions;
  sleepy?: boolean;
  coinflip?: boolean;
  /** The button that covers the sphere. */
  children?: ReactNode;
}

/** The big Orb of the main window; it grows with the window. Hovering wakes only its eyes. */
export function AetherOrb({ state, label, rings, eyes, sleepy = false, coinflip = false, children }: AetherOrbProps) {
  const [hovered, setHovered] = useState(false);
  return (
    <div
      className="relative aspect-square w-[clamp(190px,20vw,260px)] shrink-0 select-none"
      onPointerEnter={() => setHovered(true)}
      onPointerLeave={() => setHovered(false)}
    >
      <div role="img" aria-label={`Kula AETHER — stan: ${label}`} data-orb-state={state} data-orb-light="" className="absolute inset-0">
        <OrbGeometry
          state={state}
          sleepy={sleepy && !hovered}
          coinflip={coinflip}
          eyes={eyes === null ? null : { ...eyes, hovered, asleep: Boolean(eyes?.asleep || (sleepy && !hovered)) }}
        />
        {rings?.("92%")}
      </div>
      {children}
    </div>
  );
}
