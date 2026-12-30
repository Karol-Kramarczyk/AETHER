import type { ReactNode } from "react";
import { PERSONA_OPTIONS } from "../services/slashCommands";
import type { AppView, DndStatus, PersonaId, XPStats } from "../types/system";
import {
  ClipboardIcon,
  CommandIcon,
  CubeIcon,
  EyeIcon,
  HideIcon,
  MoonIcon,
  NewChatIcon,
  OrbIcon,
  PopOutIcon,
  SpeakerIcon,
} from "./icons";

const TITLES: Record<AppView, string> = {
  assistant: "AETHER Czat",
  plugins: "Wtyczki",
  activity: "Pliki i historia",
  settings: "Ustawienia",
  aetherspace: "AetherSpace",
};

/** Slim bar over the workspace: where you are on the left, tools in the middle. */
export function AppHeader({
  view,
  bell,
  dnd,
  eyesEnabled,
  orbOpen,
  persona,
  xpStats,
  scratchpadOpen,
  ambientOpen,
  ambientPlaying,
  onSelectPersona,
  onToggleScratchpad,
  onToggleAmbient,
  onNavigate,
  onOpenPalette,
  onFloatingOrb,
  onToggleEyes,
  onToggleDnd,
  onToggleOrb,
  onNewChat,
  onHideChat,
}: {
  view: AppView;
  bell?: ReactNode;
  dnd: DndStatus | null;
  eyesEnabled: boolean;
  orbOpen?: boolean;
  persona?: PersonaId;
  xpStats?: XPStats | null;
  scratchpadOpen?: boolean;
  ambientOpen?: boolean;
  ambientPlaying?: boolean;
  onSelectPersona?: (persona: PersonaId) => void;
  onToggleScratchpad?: () => void;
  onToggleAmbient?: () => void;
  onNavigate: (view: AppView) => void;
  onOpenPalette: () => void;
  onFloatingOrb: () => void;
  onToggleEyes?: () => void;
  onToggleDnd?: () => void;
  /** Given only when the window is too narrow to keep the Orb beside the workspace. */
  onToggleOrb?: () => void;
  /** Given while the conversation is on screen. */
  onNewChat?: () => void;
  onHideChat?: () => void;
}) {
  const tool = (
    label: string,
    icon: ReactNode,
    run: () => void,
    options: { pressed?: boolean; current?: boolean; expanded?: boolean; testId?: string; wide?: boolean } = {}
  ) => (
    <button
      type="button"
      aria-label={label}
      data-tip={label}
      data-testid={options.testId}
      aria-pressed={options.pressed}
      aria-expanded={options.expanded}
      aria-current={options.current ? "page" : undefined}
      onClick={run}
      className={`aether-tip rounded-full p-2 hover:bg-tint/8 hover:text-fg ${
        options.pressed || options.current || options.expanded ? "text-accent-text" : "text-muted"
      } ${options.wide ? "hidden sm:block" : ""}`}
    >
      {icon}
    </button>
  );
  return (
    <header className="relative z-30 grid h-13 shrink-0 grid-cols-[1fr_auto_1fr] items-center gap-2 border-b border-edge px-3 sm:px-4">
      <div className="flex min-w-0 items-center gap-2.5">
        <p data-testid="workspace-title" className="text-sm font-semibold whitespace-nowrap">
          {TITLES[view]}
        </p>
        {view === "assistant" && onSelectPersona && (
          <select
            aria-label="Persona odpowiedzi"
            data-testid="persona-switcher"
            value={persona ?? "konkret"}
            onChange={(e) => onSelectPersona(e.target.value as PersonaId)}
            className="hidden rounded-full border border-edge bg-surface px-2.5 py-1 text-[11px] text-fg hover:border-edge-strong sm:block"
          >
            {PERSONA_OPTIONS.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </select>
        )}
      </div>

      <div data-testid="header-tools" className="flex items-center gap-0.5">
        {onNewChat && tool("Nowa rozmowa", <NewChatIcon />, onNewChat)}
        {onHideChat && tool("Ukryj rozmowę", <HideIcon />, onHideChat, { testId: "dismiss-chat-btn" })}
        <button
          type="button"
          aria-label="Paleta poleceń (Ctrl+K)"
          onClick={onOpenPalette}
          className="mx-1 flex items-center gap-2 rounded-full border border-edge bg-tint/4 px-3 py-1.5 text-[11px] text-muted hover:border-edge-strong hover:text-fg"
        >
          <CommandIcon />
          <span className="hidden md:inline">Szukaj</span>
          <kbd className="hidden font-mono sm:inline">Ctrl+K</kbd>
        </button>
        {onToggleScratchpad &&
          tool("Szybka karteczka (/note)", <ClipboardIcon />, onToggleScratchpad, {
            pressed: Boolean(scratchpadOpen),
            testId: "header-scratchpad-btn",
          })}
        {onToggleAmbient &&
          tool("Dźwięki skupienia", <SpeakerIcon />, onToggleAmbient, {
            pressed: Boolean(ambientOpen || ambientPlaying),
            testId: "header-ambient-btn",
          })}
        {tool("AetherSpace", <CubeIcon />, () => onNavigate("aetherspace"), { current: view === "aetherspace", wide: true })}
        {tool("Pływający Orb", <PopOutIcon />, onFloatingOrb, { testId: "enter-floating-orb-btn", wide: true })}
        {onToggleEyes && tool("Oczy Orba", <EyeIcon />, onToggleEyes, { pressed: eyesEnabled, testId: "header-eyes-btn", wide: true })}
        {onToggleDnd && tool("Nie przeszkadzać", <MoonIcon />, onToggleDnd, { pressed: Boolean(dnd?.active), testId: "header-dnd-btn" })}
        {onToggleOrb && tool("Panel Orba", <OrbIcon />, onToggleOrb, { expanded: Boolean(orbOpen), testId: "orb-dock-toggle" })}
        {bell}
      </div>

      <div className="flex items-center justify-end">
        {xpStats && (
          <span
            data-testid="xp-streak-badge"
            title={`Poziom ${xpStats.level} · ${xpStats.xp} XP · Seria: ${xpStats.streak_days} dni`}
            className="hidden rounded-full border border-edge bg-surface px-2 py-0.5 text-[10px] font-medium text-muted tabular-nums lg:inline-flex"
          >
            {xpStats.xp} XP{xpStats.streak_days > 0 ? ` · ${xpStats.streak_days}d` : ""}
          </span>
        )}
      </div>
    </header>
  );
}
