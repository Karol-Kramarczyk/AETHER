import type { OrbState } from "../types/system";

interface AetherOrbProps {
  state: OrbState;
  label: string;
  heavyBrainActive?: boolean;
}

interface OrbStatePalette {
  strokePrimary: string;
  strokeSecondary: string;
  ring: string;
  core: string;
  glow: string;
  badge: string;
  telemetryCode: string;
  showOrbit: boolean;
}

const STATE_STYLES: Record<OrbState, OrbStatePalette> = {
  idle: {
    strokePrimary: "#9275E8",
    strokeSecondary: "#7B3FE4",
    ring: "border-[#9275E8]/55",
    core: "from-[#9275E8]/80 via-[#7B3FE4]/60 to-[#0A0B0E]",
    glow: "shadow-[0_0_52px_-6px_rgba(123,63,228,0.52)]",
    badge: "text-[#C5B4FA]",
    telemetryCode: "STANDBY",
    showOrbit: false,
  },
  listening: {
    strokePrimary: "#C5B4FA",
    strokeSecondary: "#7B3FE4",
    ring: "border-[#9275E8]",
    core: "from-[#D4C7FC]/95 via-[#7B3FE4]/85 to-[#13151B]",
    glow: "shadow-[0_0_72px_-4px_rgba(146,117,232,0.85)]",
    badge: "text-[#D4C7FC]",
    telemetryCode: "AUDIO LOCK",
    showOrbit: true,
  },
  thinking: {
    strokePrimary: "#9275E8",
    strokeSecondary: "#7B3FE4",
    ring: "border-[#9275E8]/90",
    core: "from-[#C5B4FA]/90 via-[#7B3FE4]/80 to-[#13151B]",
    glow: "shadow-[0_0_68px_-4px_rgba(123,63,228,0.78)]",
    badge: "text-[#C5B4FA]",
    telemetryCode: "ANALYZING",
    showOrbit: true,
  },
  planning: {
    strokePrimary: "#9275E8",
    strokeSecondary: "#7B3FE4",
    ring: "border-[#9275E8]/85",
    core: "from-[#B59FF5]/85 via-[#7B3FE4]/75 to-[#13151B]",
    glow: "shadow-[0_0_64px_-4px_rgba(123,63,228,0.72)]",
    badge: "text-[#C5B4FA]",
    telemetryCode: "PLANNING",
    showOrbit: true,
  },
  executing: {
    strokePrimary: "#C5B4FA",
    strokeSecondary: "#7B3FE4",
    ring: "border-[#9275E8]",
    core: "from-[#D4C7FC]/95 via-[#7B3FE4]/85 to-[#13151B]",
    glow: "shadow-[0_0_76px_-2px_rgba(123,63,228,0.88)]",
    badge: "text-[#D4C7FC]",
    telemetryCode: "EXECUTING",
    showOrbit: true,
  },
  awaiting_approval: {
    strokePrimary: "#E5A93C",
    strokeSecondary: "#B87E1E",
    ring: "border-[#E5A93C]/85",
    core: "from-[#F2C97D]/85 via-[#9B6B1E]/65 to-[#0A0B0E]",
    glow: "shadow-[0_0_58px_-6px_rgba(229,169,60,0.58)]",
    badge: "text-[#F2C97D]",
    telemetryCode: "AUTH HOLD",
    showOrbit: false,
  },
  paused: {
    strokePrimary: "#7AA7E8",
    strokeSecondary: "#4E6FA8",
    ring: "border-[#7AA7E8]/75",
    core: "from-[#A7C7F5]/75 via-[#4E6FA8]/60 to-[#0A0B0E]",
    glow: "shadow-[0_0_50px_-6px_rgba(122,167,232,0.5)]",
    badge: "text-[#A7C7F5]",
    telemetryCode: "PAUSED",
    showOrbit: false,
  },
  completed: {
    strokePrimary: "#5AC89A",
    strokeSecondary: "#3B8F6D",
    ring: "border-[#5AC89A]/80",
    core: "from-[#7FDAB3]/80 via-[#3B8F6D]/60 to-[#0A0B0E]",
    glow: "shadow-[0_0_56px_-6px_rgba(90,200,154,0.52)]",
    badge: "text-[#7FDAB3]",
    telemetryCode: "VERIFIED",
    showOrbit: false,
  },
  error: {
    strokePrimary: "#E05A6D",
    strokeSecondary: "#9E2B3D",
    ring: "border-[#E05A6D]/90",
    core: "from-[#F4A6B0]/80 via-[#8E2334]/75 to-[#0A0B0E]",
    glow: "shadow-[0_0_62px_-4px_rgba(224,90,109,0.68)]",
    badge: "text-[#F4A6B0]",
    telemetryCode: "ALERT",
    showOrbit: false,
  },
};

export function AetherOrb({ state, label, heavyBrainActive = false }: AetherOrbProps) {
  const palette = STATE_STYLES[state];
  const isError = state === "error";
  const isOverdrive = heavyBrainActive && !isError;
  const activeStroke = isOverdrive ? "#9275E8" : palette.strokePrimary;
  const secondaryStroke = isOverdrive ? "#7B3FE4" : palette.strokeSecondary;

  return (
    <div
      className="flex flex-col items-center gap-4"
      data-orb-state={state}
      data-heavy-brain={heavyBrainActive ? "active" : "inactive"}
    >
      <div className="relative flex h-44 w-44 items-center justify-center sm:h-52 sm:w-52">
        {/* Heavy Brain electric violet overdrive lock halo */}
        {heavyBrainActive && (
          <div
            aria-hidden="true"
            data-testid="orb-heavy-brain-halo"
            className="aether-orb-overdrive absolute inset-0 rounded-full border border-dashed border-[#7B3FE4] shadow-[0_0_46px_-4px_rgba(123,63,228,0.8)] transition-all duration-300"
          />
        )}

        {/* Precision tactical SVG scanner rings, reticle ticks & angular radar arcs */}
        <svg
          aria-hidden="true"
          data-testid="orb-tactical-svg"
          viewBox="0 0 200 200"
          className="pointer-events-none absolute inset-0 h-full w-full overflow-visible"
        >
          {/* Outer cardinal & diagonal reticle crosshair ticks */}
          <g data-testid="orb-reticle-ticks" stroke={activeStroke} strokeOpacity={isError ? 0.9 : 0.6}>
            <line x1="100" y1="2" x2="100" y2="14" strokeWidth="1.6" />
            <line x1="100" y1="186" x2="100" y2="198" strokeWidth="1.6" />
            <line x1="2" y1="100" x2="14" y2="100" strokeWidth="1.6" />
            <line x1="186" y1="100" x2="198" y2="100" strokeWidth="1.6" />
            <line x1="30" y1="30" x2="38" y2="38" strokeWidth="1.2" strokeOpacity="0.55" />
            <line x1="170" y1="30" x2="162" y2="38" strokeWidth="1.2" strokeOpacity="0.55" />
            <line x1="30" y1="170" x2="38" y2="162" strokeWidth="1.2" strokeOpacity="0.55" />
            <line x1="170" y1="170" x2="162" y2="162" strokeWidth="1.2" strokeOpacity="0.55" />
          </g>

          {/* Outer segmented angular scanner ring */}
          <g
            data-testid="orb-scanner-ring"
            style={{ transformOrigin: "100px 100px" }}
            className={
              palette.showOrbit || isOverdrive
                ? "aether-orb-thinking-ring"
                : "aether-orb-scanner-slow"
            }
          >
            <circle
              cx="100"
              cy="100"
              r="86"
              fill="none"
              stroke={activeStroke}
              strokeWidth={isOverdrive || palette.showOrbit ? "1.8" : "1.2"}
              strokeOpacity={isOverdrive || palette.showOrbit ? "0.9" : "0.45"}
              strokeDasharray="34 18 10 18"
            />
            <polygon
              points="100,9 104,15 96,15"
              fill={activeStroke}
              fillOpacity={isOverdrive || palette.showOrbit ? "0.95" : "0.65"}
            />
            <polygon
              points="100,191 104,185 96,185"
              fill={secondaryStroke}
              fillOpacity="0.7"
            />
          </g>

          {/* Inner counter-rotating radar arc ring */}
          <g
            data-testid="orb-radar-arc"
            style={{ transformOrigin: "100px 100px" }}
            className={
              palette.showOrbit || isOverdrive ? "aether-orb-counter-ring" : undefined
            }
          >
            <circle
              cx="100"
              cy="100"
              r="75"
              fill="none"
              stroke={secondaryStroke}
              strokeWidth="1.5"
              strokeOpacity={isError ? "0.85" : palette.showOrbit || isOverdrive ? "0.85" : "0.35"}
              strokeDasharray={isError ? "12 10" : "48 70 24 70"}
            />
          </g>

          {/* Crimson tactical alert frame in error state */}
          {isError && (
            <polygon
              data-testid="orb-error-reticle"
              points="100,24 176,100 100,176 24,100"
              fill="none"
              stroke="#E05A6D"
              strokeWidth="1.2"
              strokeOpacity="0.65"
              strokeDasharray="6 6"
            />
          )}
        </svg>

        {/* Precision inner bezel ring */}
        <div
          aria-hidden="true"
          className={`absolute inset-6 rounded-full border transition-colors duration-300 ${
            isOverdrive && state === "idle" ? "border-[#7B3FE4]" : palette.ring
          }`}
        />

        {/* High-contrast kinetic arc when actively thinking/listening/executing */}
        {palette.showOrbit && (
          <div
            aria-hidden="true"
            className="aether-orb-thinking-ring absolute inset-3 rounded-full border-2 border-transparent border-t-[#9275E8] border-r-[#7B3FE4]/70"
          />
        )}

        {/* Central predatory tactical core */}
        <div
          role="img"
          aria-label={`Kula AETHER — stan: ${label}`}
          className={`aether-orb-idle relative flex h-28 w-28 items-center justify-center rounded-full border bg-gradient-to-br transition-all duration-300 sm:h-32 sm:w-32 ${
            isError
              ? "border-[#E05A6D]/70"
              : isOverdrive
                ? "border-[#9275E8]/80"
                : "border-white/15"
          } ${palette.core} ${
            isOverdrive && state === "idle"
              ? "shadow-[0_0_78px_-2px_rgba(123,63,228,0.88)]"
              : palette.glow
          }`}
        >
          {/* Inner faceted tactical reticle overlay */}
          <svg
            aria-hidden="true"
            viewBox="0 0 100 100"
            className="pointer-events-none absolute inset-0 h-full w-full opacity-55"
          >
            <polygon
              points="50,14 82,32 82,68 50,86 18,68 18,32"
              fill="none"
              stroke={activeStroke}
              strokeWidth="0.9"
              strokeOpacity="0.65"
            />
            <line x1="50" y1="14" x2="50" y2="26" stroke={activeStroke} strokeWidth="0.9" />
            <line x1="50" y1="74" x2="50" y2="86" stroke={activeStroke} strokeWidth="0.9" />
            <line x1="18" y1="50" x2="30" y2="50" stroke={activeStroke} strokeWidth="0.9" />
            <line x1="70" y1="50" x2="82" y2="50" stroke={activeStroke} strokeWidth="0.9" />
          </svg>
          <div className="h-10 w-10 rounded-full bg-[#F2F2F5]/15 blur-md" />
          <div
            aria-hidden="true"
            className={`absolute h-2.5 w-2.5 rotate-45 border ${
              isError
                ? "border-[#F4A6B0] bg-[#E05A6D]/60"
                : isOverdrive
                  ? "border-[#F2F2F5] bg-[#9275E8]"
                  : "border-[#C5B4FA]/80 bg-[#7B3FE4]/55"
            }`}
          />
        </div>
      </div>

      <div className="text-center">
        <div className="inline-flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.26em] text-[#F2F2F5]/55">
          <span>AETHER</span>
          <span aria-hidden="true" className="text-[#7B3FE4]">
            //
          </span>
          <span
            data-testid="orb-telemetry-code"
            className={isError ? "text-[#F4A6B0]" : isOverdrive ? "text-[#C5B4FA]" : "text-[#9275E8]"}
          >
            {isOverdrive && state === "idle" ? "OVERDRIVE" : palette.telemetryCode}
          </span>
        </div>
        <p
          className={`mt-1 font-mono text-xs font-semibold uppercase tracking-[0.14em] ${palette.badge}`}
          data-testid="orb-status-label"
        >
          {label}
        </p>
      </div>
    </div>
  );
}
