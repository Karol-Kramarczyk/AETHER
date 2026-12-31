import { useId, type ReactNode } from "react";
import type { OrbVisualState } from "./orbVisual";

/**
 * Rounded vertical hexagon (pointy top/bottom, flat vertical left & right edges)
 * in a centered -100..100 coordinate system — single source of truth for AETHER 1.0 branding.
 */
export const HEX_PATH_OUTER =
  "M -15.6 -83 Q 0 -92 15.6 -83 L 64.1 -55 Q 79.7 -46 79.7 -28 L 79.7 28 Q 79.7 46 64.1 55 L 15.6 83 Q 0 92 -15.6 83 L -64.1 55 Q -79.7 46 -79.7 28 L -79.7 -28 Q -79.7 -46 -64.1 -55 Z";

/** Slightly inset luminous violet rim matching the matte obsidian bevel. */
export const HEX_PATH_INNER =
  "M -13.9 -74 Q 0 -82 13.9 -74 L 57.1 -49 Q 71 -41 71 -25 L 71 25 Q 71 41 57.1 49 L 13.9 74 Q 0 82 -13.9 74 L -57.1 49 Q -71 41 -71 25 L -71 -25 Q -71 -41 -57.1 -49 Z";

/** Outer listening pulse ring wrapping the hexagon perimeter. */
export const HEX_PATH_HALO =
  "M -17 -90.5 Q 0 -100 17 -90.5 L 69.8 -60 Q 86.8 -50 86.8 -30.5 L 86.8 30.5 Q 86.8 50 69.8 60 L 17 90.5 Q 0 100 -17 90.5 L -69.8 60 Q -86.8 50 -86.8 30.5 L -86.8 -30.5 Q -86.8 -50 -69.8 -60 Z";

/** The same ring drawn clockwise from the middle of the top, for a countdown. */
export const HEX_PATH_TIMER =
  "M 0 -95.25 Q 8.5 -95.25 17 -90.5 L 69.8 -60 Q 86.8 -50 86.8 -30.5 L 86.8 30.5 Q 86.8 50 69.8 60 L 17 90.5 Q 0 100 -17 90.5 L -69.8 60 Q -86.8 50 -86.8 30.5 L -86.8 -30.5 Q -86.8 -50 -69.8 -60 L -17 -90.5 Q -8.5 -95.25 0 -95.25";

/** Organic speaking wave contour wrapping the hexagon edges (animated via transform/opacity only). */
export const HEX_PATH_WAVE =
  "M 0 -95 C 18 -96 28 -79 44 -71 C 61 -63 79 -61 84 -44 C 89 -27 81 -13 85 0 C 89 13 87 30 80 46 C 73 62 56 64 41 73 C 26 82 16 96 0 95 C -16 96 -26 82 -41 73 C -56 64 -73 62 -80 46 C -87 30 -89 13 -85 0 C -81 -13 -89 -27 -84 -44 C -79 -61 -61 -63 -44 -71 C -28 -79 -18 -96 0 -95 Z";

/** Eyes around their own centre. Arcs smile up when awake and turn over in sleep. */
export const EYE_ARC = "M-12 6A12 12.5 0 0 1 12 6";
export const EYE_ARC_CLOSED = "M-12 -6A12 12.5 0 0 0 12 -6";
export const EYE_CROSS = "M-8.7 -8.7L8.7 8.7M8.7 -8.7L-8.7 8.7";

/** Colours of the rim and of its light. Looks that are not listed keep the violet of AETHER. */
export const TONES = ["violet", "consent", "blocked", "success", "focus", "sleep", "muted"] as const;
export type OrbTone = (typeof TONES)[number];
export const TONE_OF: Record<OrbVisualState, OrbTone> = {
  muted: "muted",
  blocked: "blocked",
  consent: "consent",
  listening: "violet",
  thinking: "violet",
  speaking: "violet",
  success: "success",
  focus: "focus",
  music: "violet",
  sleep: "sleep",
  idle: "violet",
};

/** Stops from the upper left to the lower right edge; a skin replaces only the violet ones. */
const RIM: Record<Exclude<OrbTone, "consent">, [string, string, string]> = {
  violet: ["var(--rim-1, #C4A8FF)", "var(--rim-2, #AD8AFA)", "var(--rim-3, #9469F0)"],
  blocked: ["#DD6262", "#C84444", "#B23232"],
  success: ["#62DFBA", "#3FD3A0", "#34D399"],
  focus: ["#66648C", "#504E78", "#46466E"],
  sleep: ["#706B91", "#625B84", "#574F7A"],
  muted: ["#636073", "#4C495B", "#3B3948"],
};

export function RimGradient({ id, tone }: { id: string; tone: OrbTone }) {
  if (tone === "consent") {
    // From violet below to amber above, through the light of both.
    return (
      <linearGradient id={id} x1="0.165" y1="0.994" x2="0.885" y2="0.044">
        <stop stopColor="#7B3FE4" />
        <stop offset="0.15" stopColor="#A05FF6" />
        <stop offset="0.25" stopColor="#E8A0C4" />
        <stop offset="0.35" stopColor="#F9B65C" />
        <stop offset="0.7" stopColor="#F8AD38" />
        <stop offset="1" stopColor="#F59E0B" />
      </linearGradient>
    );
  }
  const [from, middle, to] = RIM[tone];
  return (
    <linearGradient id={id} x1="0.15" y1="0" x2="0.85" y2="1">
      <stop stopColor={from} />
      <stop offset="0.48" stopColor={middle} />
      <stop offset="1" stopColor={to} />
    </linearGradient>
  );
}

/** The one sign that may stand over the upper right edge, drawn around its own centre. */
export type OrbBadge = Extract<OrbVisualState, "music" | "consent" | "focus">;
export const BADGES: Record<OrbBadge, { color: string; shape: ReactNode }> = {
  music: {
    color: "#B794FF",
    shape: (
      <path
        fill="currentColor"
        d="M-.5 -14.2Q.6 -15.2 1 -14.2C3.4 -8.6 10.2 -8.4 10.2 -1.9C10.2 .8 9.2 2.5 8 3.3C7.4 3.6 7 3.1 7.3 2.5C8.8 -1.2 7 -4.8 1.6 -6.7V9.2C1.6 12.6 -1.9 14.8 -5.1 14.8C-8 14.8 -10.1 13 -10.1 10.4C-10.1 7.5 -7 5.2 -3.8 5.2C-2.6 5.2 -1.4 5.4 -.5 5.9Z"
      />
    ),
  },
  consent: {
    color: "#F9A826",
    shape: (
      <>
        <path
          fill="currentColor"
          fillOpacity="0.24"
          stroke="currentColor"
          strokeWidth="2.6"
          strokeLinejoin="round"
          d="M0 -13.1Q-4.6 -9.8 -10.9 -8.9V-1.8C-10.9 5.2 -6 10.3 0 13.1C6 10.3 10.9 5.2 10.9 -1.8V-8.9Q4.6 -9.8 0 -13.1Z"
        />
        <path fill="currentColor" d="M0 -9.3Q-3.4 -7 -7.8 -6.2V-1.6C-7.8 3.8 -4.4 7.3 0 9.6Z" />
      </>
    ),
  },
  focus: {
    color: "#7472A3",
    shape: <path fill="currentColor" d="M-2.5 -12A12.3 12.3 0 1 0 11.5 4.3A11.4 11.4 0 0 1 -2.5 -12Z" />,
  },
};
/** Its place in the coordinates of the hexagon; it ends before the bars that slide out at the right edge. */
export const BADGE_X = 69;
export const BADGE_Y = -84;

export interface AetherBrandMarkProps {
  /** Pixel size (width & height). Automatically switches to micro proportions at <= 24px. */
  size?: number;
  variant?: "default" | "micro";
  /** The same looks as those of the Orb, without its movements. */
  state?: OrbVisualState;
  className?: string;
  decorative?: boolean;
  label?: string;
}

/** Colour of the eyes where it differs from the lavender white. */
const EYE_COLOR: Partial<Record<OrbVisualState, string>> = {
  muted: "#6A677A",
  blocked: "#DD5F58",
  success: "#57D9AE",
  focus: "#7D77A1",
  sleep: "#8983AB",
};
const TILT: Partial<Record<OrbVisualState, number>> = { music: -2.5, sleep: 2.5 };

/** Lightweight inline SVG signet of AETHER 1.0: rounded obsidian hexagon, violet rim, lavender pill eyes. Only the comet moves. */
export function AetherBrandMark({
  size = 24,
  variant,
  state = "idle",
  className = "",
  decorative = true,
  label = "AETHER",
}: AetherBrandMarkProps) {
  const id = useId().replace(/\W/g, "");
  const micro = variant === "micro" || (variant === undefined && size <= 24);
  const muted = state === "muted";
  const eyeW = micro ? 22 : 17.5;
  const eyeH = micro ? 42 : 35;
  const eyeX = micro ? 26 : 24;
  const line =
    state === "success" || state === "music" ? EYE_ARC : state === "sleep" ? EYE_ARC_CLOSED : state === "blocked" ? EYE_CROSS : null;
  const badge = !micro && state in BADGES ? BADGES[state as OrbBadge] : null;

  return (
    <svg
      viewBox="-104 -104 208 208"
      width={size}
      height={size}
      aria-hidden={decorative ? "true" : undefined}
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : label}
      data-testid="aether-brand-mark"
      data-brand-state={state}
      className={`shrink-0 ${className}`}
    >
      <defs>
        <radialGradient id={`${id}body`} cx="44%" cy="32%" r="72%">
          <stop offset="0%" stopColor="#262334" />
          <stop offset="48%" stopColor="#181622" />
          <stop offset="100%" stopColor="#111018" />
        </radialGradient>
        <RimGradient id={`${id}rim`} tone={TONE_OF[state]} />
        <linearGradient id={`${id}eye`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#FFFFFF" />
          <stop offset="55%" stopColor="#F5F0FF" />
          <stop offset="100%" stopColor="#DFCCFF" />
        </linearGradient>
      </defs>

      {state === "listening" && (
        <path d={HEX_PATH_HALO} fill="none" stroke="#9D7BFF" strokeOpacity="0.45" strokeWidth={micro ? 6 : 4} />
      )}
      {state === "speaking" && (
        <path d={HEX_PATH_WAVE} fill="none" stroke="#B794FF" strokeOpacity="0.65" strokeWidth={micro ? 5 : 3.5} />
      )}

      <g transform={TILT[state] ? `rotate(${TILT[state]})` : undefined}>
        {/* Outer matte obsidian hexagon */}
        <path d={HEX_PATH_OUTER} fill={`url(#${id}body)`} stroke={muted ? "#363442" : "#2D2940"} strokeWidth="3.5" />

        {/* Luminous inner rim */}
        <path d={HEX_PATH_INNER} fill="none" stroke={`url(#${id}rim)`} strokeWidth={micro ? 10.5 : 6.5} strokeOpacity="0.95" />
        {state === "thinking" && (
          <path
            data-testid="brand-comet"
            className="brand-comet"
            d={HEX_PATH_INNER}
            fill="none"
            stroke="#F5F0FF"
            strokeWidth={micro ? 15 : 10}
            strokeLinecap="round"
            pathLength="100"
            strokeDasharray="7 93"
            strokeDashoffset="-10"
          />
        )}

        {/* Friendly vertical pill eyes, or the lines of a smile, a refusal and sleep */}
        {[-eyeX, eyeX].map((x) => (
          <g
            key={x}
            transform={`translate(${state === "thinking" ? x + 4.4 : x} ${state === "thinking" ? (x < 0 ? -1 : -4.4) : 0})`}
            fill={EYE_COLOR[state] ?? `url(#${id}eye)`}
            opacity={muted ? 0.45 : 1}
          >
            {line ? (
              <path
                d={line}
                fill="none"
                stroke={EYE_COLOR[state] ?? "#EBDDFF"}
                strokeWidth={micro ? 10 : 6.5}
                strokeLinecap="round"
                transform={micro ? "scale(1.25)" : undefined}
              />
            ) : (
              <rect x={-eyeW / 2} y={-eyeH / 2} width={eyeW} height={eyeH} rx={eyeW / 2} />
            )}
          </g>
        ))}

        {/* Diagonal mute slash */}
        {muted && (
          <line x1="-56" y1="56" x2="56" y2="-56" stroke="#6E6B7E" strokeWidth={micro ? 11 : 8} strokeLinecap="round" />
        )}
      </g>

      {badge && (
        <g data-testid="brand-badge" color={badge.color} transform={`translate(${BADGE_X} ${BADGE_Y})`}>
          {badge.shape}
        </g>
      )}
    </svg>
  );
}
