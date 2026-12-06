import type { OrbState } from "../types/system";

interface AetherOrbProps {
  state: OrbState;
  label: string;
}

const STATE_STYLES: Record<
  OrbState,
  { ring: string; core: string; glow: string; badge: string }
> = {
  idle: {
    ring: "border-[#9275E8]/45",
    core: "from-[#9275E8]/75 via-[#6C52C9]/60 to-[#191A20]",
    glow: "shadow-[0_0_48px_-8px_rgba(146,117,232,0.45)]",
    badge: "text-[#9275E8]",
  },
  thinking: {
    ring: "border-[#9275E8]/80",
    core: "from-[#B59FF5]/85 via-[#9275E8]/70 to-[#241E3D]",
    glow: "shadow-[0_0_64px_-4px_rgba(146,117,232,0.7)]",
    badge: "text-[#C5B4FA]",
  },
  error: {
    ring: "border-[#E05A6D]/70",
    core: "from-[#E05A6D]/70 via-[#7E2938]/60 to-[#191A20]",
    glow: "shadow-[0_0_48px_-8px_rgba(224,90,109,0.5)]",
    badge: "text-[#F08A98]",
  },
};

export function AetherOrb({ state, label }: AetherOrbProps) {
  const palette = STATE_STYLES[state];

  return (
    <div className="flex flex-col items-center gap-5" data-orb-state={state}>
      <div className="relative flex h-44 w-44 items-center justify-center sm:h-52 sm:w-52">
        {/* Outer subtle halo */}
        <div
          aria-hidden="true"
          className={`absolute inset-2 rounded-full border transition-colors duration-500 ${palette.ring}`}
        />

        {/* Lightweight orbital indicator shown only while thinking */}
        {state === "thinking" && (
          <div
            aria-hidden="true"
            className="aether-orb-thinking-ring absolute inset-0 rounded-full border-2 border-transparent border-t-[#9275E8] border-r-[#9275E8]/40"
          />
        )}

        {/* Core sphere */}
        <div
          role="img"
          aria-label={`Kula AETHER — stan: ${label}`}
          className={`aether-orb-idle relative flex h-32 w-32 items-center justify-center rounded-full border border-white/10 bg-gradient-to-br transition-all duration-500 sm:h-36 sm:w-36 ${palette.core} ${palette.glow}`}
        >
          <div className="h-14 w-14 rounded-full bg-white/10 blur-md" />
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
