import { useId, useState, type CSSProperties, type ReactNode } from "react";
import type { OrbState } from "../types/system";
import { HEX_PATH_HALO, HEX_PATH_INNER, HEX_PATH_OUTER, HEX_PATH_WAVE } from "./AetherBrandMark";
import { OrbEyes, type OrbEyesProps } from "./OrbEyes";

type OrbMotion = "idle" | "listening" | "speaking" | "working" | "still";
type OrbVisualState = "idle" | "listening" | "speaking" | "muted";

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
  idle: { color: "#9D7BFF", text: "text-fg/75", motion: "idle" },
  listening: { color: "#9D7BFF", text: "text-accent-pale", motion: "listening" },
  thinking: working,
  planning: working,
  executing: working,
  speaking: { color: "#B492FF", text: "text-accent-pale", motion: "speaking" },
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
      <circle r={radius} strokeWidth="1" strokeOpacity="0.32" />
      <circle r={radius} strokeWidth="2.6" strokeLinecap="round" pathLength="360" strokeDasharray={dash} />
    </svg>
  </span>
);

/** Rounded obsidian hexagon Orb. CSS decides by `data-orb-motion` & `data-orb-visual-state` which layers animate (transform & opacity only). */
export function OrbGeometry({
  state,
  eyes = {},
  sleepy = false,
  coinflip = false,
  muted = false,
}: {
  state: OrbState;
  eyes?: OrbEyesOptions;
  sleepy?: boolean;
  coinflip?: boolean;
  muted?: boolean;
}) {
  const id = useId().replace(/\W/g, "");
  const { color, motion } = STATE_PALETTES[state];
  const visualState: OrbVisualState = muted
    ? "muted"
    : state === "listening"
      ? "listening"
      : state === "speaking"
        ? "speaking"
        : "idle";
  const effectiveMotion: OrbMotion = muted ? "still" : motion;

  return (
    <span
      aria-hidden="true"
      data-testid="orb-geometry"
      data-orb-shape="hexagon"
      data-orb-motion={effectiveMotion}
      data-orb-visual-state={visualState}
      data-orb-muted={muted ? "true" : undefined}
      data-orb-sleepy={sleepy && state === "idle" && !muted ? "true" : undefined}
      className={`aether-orb ${eyes?.feeling === "boop" ? "orb-boop" : ""} ${coinflip ? "orb-coinflip" : ""}`}
      style={{ "--orb": muted ? "#565366" : color } as CSSProperties}
    >
      <span className="orb-aura" />

      {/* Listening double pulsing hexagonal halo (transform + opacity only) */}
      <span className="orb-halo orb-hex-halo" data-testid="orb-listening-halo">
        <svg viewBox="-106 -106 212 212">
          <path d={HEX_PATH_HALO} stroke="var(--orb)" strokeWidth="3.5" strokeOpacity="0.88" />
          <path d={HEX_PATH_HALO} stroke="var(--orb)" strokeWidth="7.5" strokeOpacity="0.24" />
        </svg>
      </span>

      {/* Speaking luminous wave contour wrapping the hexagon perimeter (transform + opacity only) */}
      <span className="orb-hex-wave" data-testid="orb-speaking-wave">
        <svg viewBox="-106 -106 212 212">
          <path d={HEX_PATH_WAVE} stroke="var(--orb)" strokeWidth="3.2" strokeOpacity="0.9" />
          <path d={HEX_PATH_WAVE} stroke="#E4D4FF" strokeWidth="1.5" strokeOpacity="0.55" />
        </svg>
      </span>

      {/* Matte obsidian rounded hexagon body */}
      <svg data-testid="orb-hex-body" viewBox="-104 -104 208 208" className="orb-hex-body">
        <defs>
          <radialGradient id={`${id}body`} cx="45%" cy="28%" r="74%">
            <stop offset="0%" stopColor="var(--orb-5, #282536)" />
            <stop offset="44%" stopColor="var(--orb-3, #1C1A26)" />
            <stop offset="82%" stopColor="var(--orb-2, #14131B)" />
            <stop offset="100%" stopColor="var(--orb-1, #0E0D14)" />
          </radialGradient>
          <linearGradient id={`${id}bevel`} x1="0.15" y1="0" x2="0.85" y2="1">
            <stop offset="0%" stopColor="white" stopOpacity={muted ? "0.14" : "0.24"} />
            <stop offset="50%" stopColor="white" stopOpacity="0.05" />
            <stop offset="100%" stopColor="var(--orb)" stopOpacity={muted ? "0.18" : "0.35"} />
          </linearGradient>
        </defs>
        <path d={HEX_PATH_OUTER} fill={`url(#${id}body)`} stroke={`url(#${id}bevel)`} strokeWidth="2.5" />
      </svg>

      {gyro("rotateZ(-24deg) rotateX(70deg)", 70, "110 250")}
      {gyro("rotateZ(38deg) rotateX(66deg)", 64, "70 290")}
      {gyro("rotateZ(94deg) rotateX(72deg)", 58, "90 270")}

      {eyes && <OrbEyes state={state} {...eyes} />}

      {/* Luminous violet inner rim, subtle top sheen, and muted diagonal slash */}
      <svg data-testid="orb-reflections" viewBox="-104 -104 208 208">
        <defs>
          <linearGradient id={`${id}rim`} x1="0.15" y1="0" x2="0.85" y2="1">
            <stop offset="0%" stopColor={muted ? "#636073" : "#C4A8FF"} stopOpacity={muted ? "0.7" : "0.95"} />
            <stop offset="48%" stopColor={muted ? "#4C495B" : "#9D7BFF"} stopOpacity={muted ? "0.6" : "0.92"} />
            <stop offset="100%" stopColor={muted ? "#3B3948" : "#7B3FE4"} stopOpacity={muted ? "0.65" : "0.96"} />
          </linearGradient>
          <radialGradient id={`${id}sheen`} cx="0.45" cy="0.22" r="0.68">
            <stop stopColor="white" stopOpacity={muted ? "0.06" : "0.14"} />
            <stop offset="0.55" stopColor="white" stopOpacity="0.03" />
            <stop offset="1" stopColor="white" stopOpacity="0" />
          </radialGradient>
        </defs>
        <path d={HEX_PATH_INNER} fill={`url(#${id}sheen)`} />
        <path
          d={HEX_PATH_INNER}
          stroke={`url(#${id}rim)`}
          strokeWidth={visualState === "listening" ? "5.2" : "4.2"}
          strokeOpacity={muted ? 0.65 : 0.95}
        />
        {muted && (
          <line
            data-testid="orb-mute-slash"
            x1="-56"
            y1="56"
            x2="56"
            y2="-56"
            stroke="#737085"
            strokeWidth="7"
            strokeLinecap="round"
          />
        )}
      </svg>
    </span>
  );
}

interface AetherOrbProps {
  state: OrbState;
  label: string;
  /** Audio and timer rings drawn around the Orb, for the given diameter. */
  rings?: (size: string) => ReactNode;
  eyes?: OrbEyesOptions;
  sleepy?: boolean;
  coinflip?: boolean;
  muted?: boolean;
  /** The button that covers the Orb. */
  children?: ReactNode;
}

/** The big Orb of the main window; it grows with the window. Hovering wakes only its eyes. */
export function AetherOrb({
  state,
  label,
  rings,
  eyes,
  sleepy = false,
  coinflip = false,
  muted = false,
  children,
}: AetherOrbProps) {
  const [hovered, setHovered] = useState(false);
  return (
    <div
      className="relative aspect-square w-[clamp(190px,20vw,260px)] shrink-0 select-none"
      onPointerEnter={() => setHovered(true)}
      onPointerLeave={() => setHovered(false)}
    >
      <div
        role="img"
        aria-label={`Kula AETHER — stan: ${label}`}
        data-orb-state={state}
        data-orb-light=""
        className="absolute inset-0"
      >
        <OrbGeometry
          state={state}
          sleepy={sleepy && !hovered}
          coinflip={coinflip}
          muted={muted}
          eyes={eyes === null ? null : { ...eyes, hovered, asleep: Boolean(eyes?.asleep || (sleepy && !hovered)) }}
        />
        {rings?.("92%")}
      </div>
      {children}
    </div>
  );
}
