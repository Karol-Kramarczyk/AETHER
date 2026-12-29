import type { ReactNode } from "react";
import type { OrbState } from "../types/system";

interface AetherOrbProps {
  state: OrbState;
  label: string;
  /** Audio and timer rings drawn around the sphere. */
  rings?: ReactNode;
}

interface OrbPalette {
  accent: string;
  glow: string;
  coreTint: string;
  ring: string;
  text: string;
  active: boolean;
}

export const STATE_PALETTES: Record<OrbState, OrbPalette> = {
  sleeping: {
    accent: "#6B6E7D",
    glow: "rgba(107, 110, 125, 0.16)",
    coreTint: "rgba(107, 110, 125, 0.22)",
    ring: "rgba(255, 255, 255, 0.12)",
    text: "text-[#F2F2F5]/45",
    active: false,
  },
  idle: {
    accent: "var(--color-accent)",
    glow: "color-mix(in srgb, var(--color-accent) 34%, transparent)",
    coreTint: "color-mix(in srgb, var(--color-accent) 52%, transparent)",
    ring: "color-mix(in srgb, var(--color-accent-soft) 28%, transparent)",
    text: "text-[#F2F2F5]/75",
    active: false,
  },
  listening: {
    accent: "var(--color-accent-soft)",
    glow: "color-mix(in srgb, var(--color-accent) 55%, transparent)",
    coreTint: "color-mix(in srgb, var(--color-accent-soft) 68%, transparent)",
    ring: "color-mix(in srgb, var(--color-accent-text) 72%, transparent)",
    text: "text-accent-pale",
    active: true,
  },
  thinking: {
    accent: "var(--color-accent-soft)",
    glow: "color-mix(in srgb, var(--color-accent) 48%, transparent)",
    coreTint: "color-mix(in srgb, var(--color-accent-soft) 62%, transparent)",
    ring: "color-mix(in srgb, var(--color-accent-soft) 68%, transparent)",
    text: "text-accent-pale",
    active: true,
  },
  planning: {
    accent: "var(--color-accent-soft)",
    glow: "color-mix(in srgb, var(--color-accent) 44%, transparent)",
    coreTint: "color-mix(in srgb, var(--color-accent-soft) 58%, transparent)",
    ring: "color-mix(in srgb, var(--color-accent-soft) 60%, transparent)",
    text: "text-accent-pale",
    active: true,
  },
  executing: {
    accent: "var(--color-accent-text)",
    glow: "color-mix(in srgb, var(--color-accent) 58%, transparent)",
    coreTint: "color-mix(in srgb, var(--color-accent-text) 70%, transparent)",
    ring: "color-mix(in srgb, var(--color-accent-text) 80%, transparent)",
    text: "text-accent-pale",
    active: true,
  },
  speaking: {
    accent: "#5AC89A",
    glow: "rgba(90, 200, 154, 0.42)",
    coreTint: "rgba(90, 200, 154, 0.58)",
    ring: "rgba(127, 218, 179, 0.7)",
    text: "text-[#BFEFD9]",
    active: true,
  },
  awaiting_approval: {
    accent: "#E5A93C",
    glow: "rgba(229, 169, 60, 0.38)",
    coreTint: "rgba(229, 169, 60, 0.52)",
    ring: "rgba(242, 201, 125, 0.62)",
    text: "text-[#F2C97D]",
    active: false,
  },
  paused: {
    accent: "#7AA7E8",
    glow: "rgba(122, 167, 232, 0.34)",
    coreTint: "rgba(122, 167, 232, 0.48)",
    ring: "rgba(167, 199, 245, 0.5)",
    text: "text-[#A7C7F5]",
    active: false,
  },
  completed: {
    accent: "#5AC89A",
    glow: "rgba(90, 200, 154, 0.36)",
    coreTint: "rgba(90, 200, 154, 0.5)",
    ring: "rgba(127, 218, 179, 0.55)",
    text: "text-[#9FE2C4]",
    active: false,
  },
  error: {
    accent: "#E05A6D",
    glow: "rgba(224, 90, 109, 0.46)",
    coreTint: "rgba(224, 90, 109, 0.56)",
    ring: "rgba(244, 166, 176, 0.68)",
    text: "text-[#F4A6B0]",
    active: false,
  },
};

export function AetherOrb({ state, label, rings }: AetherOrbProps) {
  const palette = STATE_PALETTES[state];

  return (
    <div
      className="flex flex-col items-center gap-3.5 select-none"
      data-orb-state={state}
    >
      <div
        className={`relative flex h-40 w-40 items-center justify-center sm:h-44 sm:w-44 ${
          state === "speaking" ? "aether-orb-speaking" : ""
        }`}
      >
        {/* Soft ambient aura behind the glass sphere */}
        <div
          aria-hidden="true"
          className={`pointer-events-none absolute inset-1 rounded-full blur-2xl transition-all duration-500 ${
            palette.active ? "scale-105 opacity-100" : "opacity-80"
          }`}
          style={{
            background: `radial-gradient(circle, ${palette.glow} 0%, transparent 72%)`,
          }}
        />

        {/* Single hairline rotating sheen shown only when actively working */}
        {palette.active && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-2.5 animate-spin rounded-full p-px opacity-85"
            style={{
              animationDuration: "3.6s",
              background: `conic-gradient(from 0deg, transparent 0deg 215deg, ${palette.ring} 320deg, transparent 360deg)`,
              WebkitMask:
                "linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0)",
              WebkitMaskComposite: "xor",
              maskComposite: "exclude",
            }}
          />
        )}

        {rings}

        {/* Obsidian liquid-glass sphere */}
        <div
          role="img"
          aria-label={`Kula AETHER — stan: ${label}`}
          className="relative flex h-32 w-32 items-center justify-center overflow-hidden rounded-full border transition-all duration-500 sm:h-36 sm:w-36"
          style={{
            borderColor: palette.ring,
            background: `radial-gradient(circle at 32% 26%, rgba(255, 255, 255, 0.16) 0%, rgba(16, 17, 24, 0.72) 38%, rgba(8, 9, 13, 0.94) 100%)`,
            boxShadow: `0 18px 46px -14px rgba(0, 0, 0, 0.85), 0 0 42px -10px ${palette.glow}, inset 0 1px 1.5px rgba(255, 255, 255, 0.28), inset 0 -18px 34px rgba(0, 0, 0, 0.68)`,
          }}
        >
          {/* Internal floating color core */}
          <div
            aria-hidden="true"
            className={`absolute -bottom-3 h-24 w-24 rounded-full blur-xl transition-all duration-500 ${
              palette.active ? "animate-pulse scale-110" : "opacity-85"
            }`}
            style={{
              background: `radial-gradient(circle, ${palette.coreTint} 0%, transparent 72%)`,
            }}
          />

          {/* Secondary cool depth pool */}
          <div
            aria-hidden="true"
            className="absolute inset-3 rounded-full opacity-55"
            style={{
              background: `radial-gradient(circle at 68% 72%, ${palette.coreTint} 0%, transparent 58%)`,
            }}
          />

          {/* Soft glass specular highlight (upper-left) */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-4 left-5 h-7 w-12 -rotate-24 rounded-full bg-white/22 blur-[3px]"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-5 left-8 h-2.5 w-3.5 -rotate-24 rounded-full bg-white/55 blur-[0.5px]"
          />

          {/* Subtle inner rim reflection */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-[3px] rounded-full border border-white/10"
          />
        </div>
      </div>

      {/* Minimal status caption */}
      <div className="inline-flex items-center gap-2">
        <span
          aria-hidden="true"
          className={`h-1.5 w-1.5 rounded-full transition-colors duration-300 ${
            palette.active ? "animate-pulse" : ""
          }`}
          style={{
            backgroundColor: palette.accent,
            boxShadow: `0 0 8px ${palette.accent}`,
          }}
        />
        <p
          className={`text-xs font-medium tracking-wide ${palette.text}`}
          data-testid="orb-status-label"
        >
          {label}
        </p>
      </div>
    </div>
  );
}