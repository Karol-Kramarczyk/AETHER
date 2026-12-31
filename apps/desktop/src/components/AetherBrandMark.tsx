import { useId } from "react";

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

/** Organic speaking wave contour wrapping the hexagon edges (animated via transform/opacity only). */
export const HEX_PATH_WAVE =
  "M 0 -95 C 18 -96 28 -79 44 -71 C 61 -63 79 -61 84 -44 C 89 -27 81 -13 85 0 C 89 13 87 30 80 46 C 73 62 56 64 41 73 C 26 82 16 96 0 95 C -16 96 -26 82 -41 73 C -56 64 -73 62 -80 46 C -87 30 -89 13 -85 0 C -81 -13 -89 -27 -84 -44 C -79 -61 -61 -63 -44 -71 C -28 -79 -18 -96 0 -95 Z";

export type BrandMarkState = "idle" | "listening" | "speaking" | "muted";

export interface AetherBrandMarkProps {
  /** Pixel size (width & height). Automatically switches to micro proportions at <= 24px. */
  size?: number;
  variant?: "default" | "micro";
  state?: BrandMarkState;
  className?: string;
  decorative?: boolean;
  label?: string;
}

/** Lightweight inline SVG signet of AETHER 1.0: rounded obsidian hexagon, violet rim, lavender pill eyes. */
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
  const rimWidth = micro ? 10.5 : 6.5;
  const eyeW = micro ? 22 : 17.5;
  const eyeH = micro ? 42 : 35;
  const eyeX = micro ? 26 : 24;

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
        <linearGradient id={`${id}rim`} x1="0.15" y1="0" x2="0.85" y2="1">
          <stop offset="0%" stopColor={muted ? "#585666" : "#B794FF"} />
          <stop offset="50%" stopColor={muted ? "#484654" : "#8B5CF6"} />
          <stop offset="100%" stopColor={muted ? "#3C3A47" : "#7B3FE4"} />
        </linearGradient>
        <linearGradient id={`${id}eye`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={muted ? "#7C798C" : "#FFFFFF"} />
          <stop offset="55%" stopColor={muted ? "#6A677A" : "#F5F0FF"} />
          <stop offset="100%" stopColor={muted ? "#5A5769" : "#DFCCFF"} />
        </linearGradient>
      </defs>

      {state === "listening" && (
        <path d={HEX_PATH_HALO} fill="none" stroke="#9D7BFF" strokeOpacity="0.45" strokeWidth={micro ? 6 : 4} />
      )}
      {state === "speaking" && (
        <path d={HEX_PATH_WAVE} fill="none" stroke="#B794FF" strokeOpacity="0.65" strokeWidth={micro ? 5 : 3.5} />
      )}

      {/* Outer matte obsidian hexagon */}
      <path d={HEX_PATH_OUTER} fill={`url(#${id}body)`} stroke={muted ? "#363442" : "#2D2940"} strokeWidth="3.5" />

      {/* Inner luminous violet/lavender rim */}
      <path
        d={HEX_PATH_INNER}
        fill="none"
        stroke={`url(#${id}rim)`}
        strokeWidth={rimWidth}
        strokeOpacity={muted ? 0.72 : 0.95}
      />

      {/* Friendly vertical pill eyes */}
      <rect
        x={-eyeX - eyeW / 2}
        y={-eyeH / 2}
        width={eyeW}
        height={eyeH}
        rx={eyeW / 2}
        fill={`url(#${id}eye)`}
        opacity={muted ? 0.45 : 1}
      />
      <rect
        x={eyeX - eyeW / 2}
        y={-eyeH / 2}
        width={eyeW}
        height={eyeH}
        rx={eyeW / 2}
        fill={`url(#${id}eye)`}
        opacity={muted ? 0.45 : 1}
      />

      {/* Diagonal mute slash */}
      {muted && (
        <line
          x1="-56"
          y1="56"
          x2="56"
          y2="-56"
          stroke="#6E6B7E"
          strokeWidth={micro ? 11 : 8}
          strokeLinecap="round"
        />
      )}
    </svg>
  );
}
