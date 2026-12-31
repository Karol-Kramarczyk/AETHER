import { useId, useState, type CSSProperties, type ReactNode } from "react";
import type { OrbState } from "../types/system";
import {
  BADGE_X,
  BADGE_Y,
  BADGES,
  HEX_PATH_HALO,
  HEX_PATH_INNER,
  HEX_PATH_OUTER,
  HEX_PATH_WAVE,
  RimGradient,
  TONE_OF,
  TONES,
  type OrbBadge,
  type OrbTone,
} from "./AetherBrandMark";
import { OrbEyes, type OrbEyesProps } from "./OrbEyes";
import { useOrbVisual, type OrbConditions, type OrbVisualState } from "./orbVisual";

const working = { color: "var(--color-accent-pale)", text: "text-accent-pale" };

/** Colours of the text that names the state. What the Orb itself looks like is decided in `orbVisual`. */
export const STATE_PALETTES: Record<OrbState, { color: string; text: string }> = {
  sleeping: { color: "var(--text-muted)", text: "text-muted" },
  idle: { color: "#9D7BFF", text: "text-fg/75" },
  listening: { color: "#9D7BFF", text: "text-accent-pale" },
  thinking: working,
  planning: working,
  executing: working,
  speaking: { color: "#B492FF", text: "text-accent-pale" },
  awaiting_approval: { color: "var(--warn)", text: "text-warn-text" },
  paused: { color: "var(--info)", text: "text-info-text" },
  completed: { color: "var(--ok)", text: "text-ok-text" },
  error: { color: "var(--danger)", text: "text-danger-text" },
};

/** Everything about the eyes except the look; `null` when they are switched off. */
export type OrbEyesOptions = Omit<OrbEyesProps, "look"> | null;

/** Light around the hexagon. Consent has two, which meet where the colours of its rim do; a muted Orb gives none. */
const GLOW: Array<{ tone: OrbTone; color: string; side?: "above" | "below" }> = [
  { tone: "violet", color: "var(--rim-2, #8B5CF6)" },
  { tone: "consent", color: "#F59E0B", side: "above" },
  { tone: "consent", color: "#8B45F0", side: "below" },
  { tone: "blocked", color: "#E0443E" },
  { tone: "success", color: "#34D399" },
  { tone: "focus", color: "#4A4F94" },
  { tone: "sleep", color: "#7A5FC0" },
];
/** Width and opacity of the strokes that add up to a soft edge: a still picture instead of a blur. */
const GLOW_STROKES = [
  [78, 0.007],
  [70, 0.009],
  [62, 0.011],
  [54, 0.013],
  [47, 0.015],
  [40, 0.018],
  [33, 0.021],
  [27, 0.024],
  [21, 0.028],
  [15, 0.034],
  [10, 0.045],
  [5, 0.06],
];
const RIM_LIGHT = [
  [16, 0.045],
  [12.5, 0.06],
  [9.5, 0.09],
  [6.5, 0.14],
];
/** Strokes of the comet, which all end at its head: tail (in hundredths of the rim), width, opacity, share of white. */
const COMET: Array<[tail: number, width: number, opacity: number, white: number]> = [
  // Its light.
  [4.2, 28, 0.07, 0],
  [2.6, 21, 0.12, 0],
  [1.1, 14.5, 0.22, 5],
  // The beam widens and brightens towards the head. Fewer strokes than these show as steps.
  ...Array.from({ length: 10 }, (_, at): [number, number, number, number] => {
    const near = at / 9;
    return [0.3 + 18 * (1 - near) ** 1.25, 3.6 + 6 * near ** 1.15, 0.165 + 0.175 * near, 25 + 75 * near];
  }),
  [0.01, 10.2, 1, 100],
];
/** Looks without any light of their own, in which a lost connection may be told by the glow. */
const QUIET = new Set<OrbVisualState>(["idle", "focus", "sleep", "music"]);

/**
 * The rounded obsidian hexagon. Every colour of the rim and of its light is a still layer of its own, so a change of
 * the look only fades one over another. CSS decides by `data-orb-visual-state` what moves: transform, opacity and, in
 * the comet, the offset of a dash.
 */
export function OrbGeometry({
  look,
  eyes = {},
  coinflip = false,
  offline = false,
}: {
  look: OrbVisualState;
  eyes?: OrbEyesOptions;
  coinflip?: boolean;
  /** No backend: the light around a resting Orb stays red. */
  offline?: boolean;
}) {
  const id = useId().replace(/\W/g, "");
  const tone = TONE_OF[look];
  const glow = offline && QUIET.has(look) ? "blocked" : tone;
  const muted = look === "muted";
  // CSS starts no transition from an animated value, so when the music stops the head first ends its bar, upright.
  const [swaying, setSwaying] = useState(false);
  if (look === "music" && !swaying) {
    setSwaying(true);
  }

  return (
    <span
      aria-hidden="true"
      data-testid="orb-geometry"
      data-orb-shape="hexagon"
      data-orb-visual-state={look}
      data-orb-muted={muted ? "true" : undefined}
      data-orb-offline={offline ? "true" : undefined}
      className={`aether-orb ${eyes?.feeling === "boop" ? "orb-boop" : ""} ${coinflip ? "orb-coinflip" : ""}`}
    >
      {/* The head: everything that sways to the music, without the sign over its corner */}
      <span
        className="orb-figure"
        data-swaying={swaying || undefined}
        onAnimationIteration={(e) => e.animationName === "orb-sway" && look !== "music" && setSwaying(false)}
      >
        <span className="orb-aura">
          <svg viewBox="-140 -140 280 280">
            <defs>
              {(["above", "below"] as const).map((side) => (
                <mask key={side} id={`${id}${side}`} maskUnits="userSpaceOnUse" x="-140" y="-140" width="280" height="280">
                  <linearGradient id={`${id}${side}fade`} gradientUnits="userSpaceOnUse" x1="-40" y1="66" x2="-4" y2="14">
                    <stop stopColor="white" stopOpacity={side === "above" ? 0 : 1} />
                    <stop offset="1" stopColor="white" stopOpacity={side === "above" ? 1 : 0} />
                  </linearGradient>
                  <rect x="-140" y="-140" width="280" height="280" fill={`url(#${id}${side}fade)`} />
                </mask>
              ))}
              <g id={`${id}glow`} strokeLinejoin="round">
                {GLOW_STROKES.map(([width, opacity]) => (
                  <path key={width} d={HEX_PATH_OUTER} strokeWidth={width} strokeOpacity={opacity} />
                ))}
              </g>
            </defs>
            {GLOW.map((item) => (
              <use
                key={item.color}
                href={`#${id}glow`}
                className="orb-tone"
                data-on={item.tone === glow || undefined}
                stroke={item.color}
                mask={item.side && `url(#${id}${item.side})`}
              />
            ))}
          </svg>
        </span>

        {/* Listening double pulsing hexagonal halo (transform + opacity only) */}
        <span className="orb-hex-halo" data-testid="orb-listening-halo">
          <svg viewBox="-106 -106 212 212">
            <path d={HEX_PATH_HALO} stroke="var(--rim-2, #9D7BFF)" strokeWidth="3.5" strokeOpacity="0.88" />
            <path d={HEX_PATH_HALO} stroke="var(--rim-2, #9D7BFF)" strokeWidth="7.5" strokeOpacity="0.24" />
          </svg>
        </span>

        {/* Speaking luminous wave contour wrapping the hexagon perimeter (transform + opacity only) */}
        <span className="orb-hex-wave" data-testid="orb-speaking-wave">
          <svg viewBox="-106 -106 212 212">
            <path d={HEX_PATH_WAVE} stroke="var(--rim-2, #B492FF)" strokeWidth="3.2" strokeOpacity="0.9" />
            <path d={HEX_PATH_WAVE} stroke="#E4D4FF" strokeWidth="1.5" strokeOpacity="0.55" />
          </svg>
        </span>

        {/* Matte obsidian body with a soft light on its upper left side */}
        <svg data-testid="orb-hex-body" viewBox="-104 -104 208 208" className="orb-hex-body">
          <defs>
            <radialGradient id={`${id}body`} cx="45%" cy="28%" r="74%">
              <stop offset="0%" stopColor="var(--orb-5, #282536)" />
              <stop offset="44%" stopColor="var(--orb-3, #1C1A26)" />
              <stop offset="82%" stopColor="var(--orb-2, #14131B)" />
              <stop offset="100%" stopColor="var(--orb-1, #0E0D14)" />
            </radialGradient>
            <linearGradient id={`${id}bevel`} x1="0.15" y1="0" x2="0.85" y2="1">
              <stop stopColor="white" stopOpacity={muted ? "0.14" : "0.28"} />
              <stop offset="0.5" stopColor="white" stopOpacity="0.09" />
              <stop offset="1" stopColor="white" stopOpacity={muted ? "0.08" : "0.16"} />
            </linearGradient>
            <linearGradient id={`${id}edge`} x1="0.05" y1="0.1" x2="0.9" y2="0.9">
              <stop stopColor="white" stopOpacity={muted ? "0.07" : "0.17"} />
              <stop offset="0.45" stopColor="white" stopOpacity="0.06" />
              <stop offset="1" stopColor="white" stopOpacity="0.05" />
            </linearGradient>
            <radialGradient id={`${id}sheen`} cx="0.22" cy="0.24" r="0.44">
              <stop stopColor="white" stopOpacity={muted ? "0.06" : "0.18"} />
              <stop offset="0.5" stopColor="white" stopOpacity={muted ? "0.03" : "0.07"} />
              <stop offset="1" stopColor="white" stopOpacity="0" />
            </radialGradient>
          </defs>
          <path d={HEX_PATH_OUTER} fill={`url(#${id}body)`} stroke={`url(#${id}bevel)`} strokeWidth="2.2" />
          <path d={HEX_PATH_OUTER} fill={`url(#${id}edge)`} />
          <path d={HEX_PATH_INNER} fill={`url(#${id}body)`} />
          <path d={HEX_PATH_INNER} fill={`url(#${id}sheen)`} />
        </svg>

        {eyes && <OrbEyes look={look} {...eyes} />}

        <span className="orb-rim" data-testid="orb-rim" data-tone={tone}>
          <svg viewBox="-104 -104 208 208">
            <defs>
              {TONES.map((item) => (
                <RimGradient key={item} id={`${id}${item}`} tone={item} />
              ))}
            </defs>
            {TONES.map((item) => (
              <g key={item} className="orb-tone" data-on={item === tone || undefined} stroke={`url(#${id}${item})`}>
                {item !== "muted" &&
                  RIM_LIGHT.map(([width, opacity]) => (
                    <path key={width} d={HEX_PATH_INNER} strokeWidth={width} strokeOpacity={opacity} />
                  ))}
                <path d={HEX_PATH_INNER} strokeWidth="3.6" />
              </g>
            ))}
            {muted && (
              <line data-testid="orb-mute-slash" x1="-56" y1="56" x2="56" y2="-56" stroke="#737085" strokeWidth="7" strokeLinecap="round" />
            )}
          </svg>
        </span>

        {/* Thinking: one light runs clockwise along the rim */}
        <span className="orb-comet" data-testid="orb-comet">
          <svg viewBox="-104 -104 208 208" strokeLinecap="round">
            {COMET.map(([tail, width, opacity, white]) => (
              <path
                key={width}
                d={HEX_PATH_INNER}
                pathLength="100"
                stroke={`color-mix(in srgb, white ${white}%, var(--rim-2, #A470FF))`}
                strokeWidth={width}
                strokeOpacity={opacity}
                style={{ "--tail": `${tail}px` } as CSSProperties}
              />
            ))}
          </svg>
        </span>
      </span>

      {(Object.keys(BADGES) as OrbBadge[]).map((name) => (
        <span
          key={name}
          className="orb-badge"
          data-badge={name}
          data-on={look === name || undefined}
          style={{ left: `${50 + BADGE_X / 2.08}%`, top: `${50 + BADGE_Y / 2.08}%` }}
        >
          <svg viewBox="-26 -26 52 52" color={BADGES[name].color}>
            <defs>
              <radialGradient id={`${id}${name}badge`}>
                <stop stopColor="currentColor" stopOpacity="0.24" />
                <stop offset="0.5" stopColor="currentColor" stopOpacity="0.09" />
                <stop offset="0.8" stopColor="currentColor" stopOpacity="0.02" />
                <stop offset="1" stopColor="currentColor" stopOpacity="0" />
              </radialGradient>
            </defs>
            {name !== "focus" && <circle r="26" fill={`url(#${id}${name}badge)`} />}
            {BADGES[name].shape}
          </svg>
        </span>
      ))}
    </span>
  );
}

interface AetherOrbProps extends OrbConditions {
  state: OrbState;
  label: string;
  /** What was refused or failed last; a new text makes the Orb react. */
  errorMessage?: string | null;
  offline?: boolean;
  /** Audio and timer rings drawn around the Orb, for the given size. */
  rings?: (size: string) => ReactNode;
  eyes?: OrbEyesOptions;
  coinflip?: boolean;
  /** The button that covers the Orb. */
  children?: ReactNode;
}

/** The big Orb of the main window; it grows with the window. Hovering wakes it. */
export function AetherOrb({
  state,
  label,
  errorMessage,
  offline = false,
  rings,
  eyes,
  coinflip = false,
  muted,
  focus,
  music,
  sleep,
  children,
}: AetherOrbProps) {
  const [hovered, setHovered] = useState(false);
  const look = useOrbVisual({ state, errorMessage, muted, focus, music, sleep: sleep && !hovered });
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
        <OrbGeometry look={look} offline={offline} coinflip={coinflip} eyes={eyes === null ? null : { ...eyes, hovered }} />
        {rings?.("100%")}
      </div>
      {children}
    </div>
  );
}
