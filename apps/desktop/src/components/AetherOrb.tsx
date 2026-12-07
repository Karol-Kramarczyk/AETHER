import type { OrbState } from "../types/system";

interface AetherOrbProps {
  state: OrbState;
  label: string;
  heavyBrainActive?: boolean;
}

const STATE_STYLES: Record<
  OrbState,
  { ring: string; core: string; glow: string; badge: string; showOrbit: boolean }
> = {
  idle: {
    ring: "border-[#9275E8]/45",
    core: "from-[#9275E8]/75 via-[#6C52C9]/60 to-[#191A20]",
    glow: "shadow-[0_0_48px_-8px_rgba(146,117,232,0.45)]",
    badge: "text-[#9275E8]",
    showOrbit: false,
  },
  listening: {
    ring: "border-[#9275E8]/90",
    core: "from-[#C5B4FA]/90 via-[#9275E8]/80 to-[#221A3B]",
    glow: "shadow-[0_0_68px_-4px_rgba(146,117,232,0.78)]",
    badge: "text-[#D4C7FC]",
    showOrbit: true,
  },
  thinking: {
    ring: "border-[#9275E8]/80",
    core: "from-[#B59FF5]/85 via-[#9275E8]/70 to-[#241E3D]",
    glow: "shadow-[0_0_64px_-4px_rgba(146,117,232,0.7)]",
    badge: "text-[#C5B4FA]",
    showOrbit: true,
  },
  planning: {
    ring: "border-[#9275E8]/75",
    core: "from-[#B59FF5]/80 via-[#9275E8]/65 to-[#241E3D]",
    glow: "shadow-[0_0_60px_-6px_rgba(146,117,232,0.65)]",
    badge: "text-[#C5B4FA]",
    showOrbit: true,
  },
  executing: {
    ring: "border-[#9275E8]",
    core: "from-[#C5B4FA]/90 via-[#9275E8]/80 to-[#241E3D]",
    glow: "shadow-[0_0_72px_-4px_rgba(146,117,232,0.8)]",
    badge: "text-[#D4C7FC]",
    showOrbit: true,
  },
  awaiting_approval: {
    ring: "border-[#E5A93C]/75",
    core: "from-[#E5A93C]/75 via-[#9B6B1E]/60 to-[#191A20]",
    glow: "shadow-[0_0_52px_-8px_rgba(229,169,60,0.5)]",
    badge: "text-[#F2C97D]",
    showOrbit: false,
  },
  paused: {
    ring: "border-[#7AA7E8]/70",
    core: "from-[#7AA7E8]/65 via-[#4E6FA8]/55 to-[#191A20]",
    glow: "shadow-[0_0_48px_-8px_rgba(122,167,232,0.45)]",
    badge: "text-[#A7C7F5]",
    showOrbit: false,
  },
  completed: {
    ring: "border-[#5AC89A]/70",
    core: "from-[#5AC89A]/70 via-[#3B8F6D]/60 to-[#191A20]",
    glow: "shadow-[0_0_52px_-8px_rgba(90,200,154,0.45)]",
    badge: "text-[#7FDAB3]",
    showOrbit: false,
  },
  error: {
    ring: "border-[#E05A6D]/70",
    core: "from-[#E05A6D]/70 via-[#7E2938]/60 to-[#191A20]",
    glow: "shadow-[0_0_48px_-8px_rgba(224,90,109,0.5)]",
    badge: "text-[#F08A98]",
    showOrbit: false,
  },
};

export function AetherOrb({ state, label, heavyBrainActive = false }: AetherOrbProps) {
  const palette = STATE_STYLES[state];

  return (
    <div
      className="flex flex-col items-center gap-4"
      data-orb-state={state}
      data-heavy-brain={heavyBrainActive ? "active" : "inactive"}
    >
      <div className="relative flex h-40 w-40 items-center justify-center sm:h-48 sm:w-48">
        {heavyBrainActive && (
          <div
            aria-hidden="true"
            data-testid="orb-heavy-brain-halo"
            className="absolute inset-0 rounded-full border border-dashed border-[#9275E8]/70 shadow-[0_0_38px_-6px_rgba(146,117,232,0.65)] transition-all duration-500"
          />
        )}

        <div
          aria-hidden="true"
          className={`absolute inset-2 rounded-full border transition-colors duration-500 ${
            heavyBrainActive && state === "idle" ? "border-[#9275E8]/85" : palette.ring
          }`}
        />

        {palette.showOrbit && (
          <div
            aria-hidden="true"
            className="aether-orb-thinking-ring absolute inset-0 rounded-full border-2 border-transparent border-t-[#9275E8] border-r-[#9275E8]/40"
          />
        )}

        <div
          role="img"
          aria-label={`Kula AETHER — stan: ${label}`}
          className={`aether-orb-idle relative flex h-28 w-28 items-center justify-center rounded-full border border-white/10 bg-gradient-to-br transition-all duration-500 sm:h-32 sm:w-32 ${palette.core} ${
            heavyBrainActive && state === "idle"
              ? "shadow-[0_0_68px_-4px_rgba(146,117,232,0.75)]"
              : palette.glow
          }`}
        >
          <div className="h-12 w-12 rounded-full bg-white/10 blur-md" />
        </div>
      </div>

      <div className="text-center">
        <p className="text-xs uppercase tracking-[0.28em] text-[#F2F2F5]/55">AETHER</p>
        <p className={`mt-1 text-sm font-medium ${palette.badge}`} data-testid="orb-status-label">
          {label}
        </p>
      </div>
    </div>
  );
}
