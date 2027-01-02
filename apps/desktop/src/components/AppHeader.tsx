import type { ReactNode } from "react";
import { ENABLE_AETHER_SPACE } from "../config/features";
import { PERSONA_MODES } from "../services/slashCommands";
import type { AppView, DndStatus, PersonaMode, ReminderItem, XPStats } from "../types/system";
import {
  ClipboardIcon,
  CommandIcon,
  CubeIcon,
  ChevronIcon,
  EyeIcon,
  HideIcon,
  MoonIcon,
  NewChatIcon,
  OrbIcon,
  PopOutIcon,
  SpeakerIcon,
} from "./icons";
import { AetherBrandMark } from "./AetherBrandMark";
import type { OrbVisualState } from "./orbVisual";
import { useNearest } from "./OrbWidget";
import { runningName } from "./RemindersPanel";

const TITLES: Record<AppView, string> = {
  assistant: "AETHER Czat",
  plugins: "Wtyczki",
  activity: "Pliki i historia",
  settings: "Ustawienia",
  aetherspace: "AetherSpace",
  hud: "HUD systemu",
  audit: "Centrum Audytu",
  vault: "Skarbiec Notatek",
};

const NO_TIMERS: ReminderItem[] = [];

/** The nearest countdown; there is no pill while nothing counts down. */
function TimerPill({ timers, onOpen }: { timers: ReminderItem[]; onOpen: () => void }) {
  const nearest = useNearest(timers);
  if (!nearest) {
    return null;
  }
  const name = runningName(nearest.item);
  return (
    <button
      type="button"
      data-testid="header-timer-pill"
      aria-label={`${name}: zostało ${nearest.left}`}
      onClick={onOpen}
      className="flex shrink-0 items-center gap-1.5 rounded-full border border-edge bg-surface px-2.5 py-1 text-[11px] whitespace-nowrap text-muted lit-tint/4 lit-ring-edge-strong hover:text-fg"
    >
      <span className="hidden max-w-28 truncate lg:inline">{name}</span>
      <span className="font-medium text-fg tabular-nums">{nearest.left}</span>
      {timers.length > 1 && <span className="tabular-nums">+{timers.length - 1}</span>}
    </button>
  );
}

/** Slim bar over the workspace: where you are on the left, tools in the middle. */
export function AppHeader({
  view,
  bell,
  dnd,
  eyesEnabled,
  orbLook,
  orbOpen,
  personaMode,
  xpStats,
  scratchpadOpen,
  ambientOpen,
  ambientPlaying,
  timers = NO_TIMERS,
  onOpenTimers,
  onSelectPersonaMode,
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
  /** Given while the Orb itself is not on screen: the mark by the title takes over its look. */
  orbLook?: OrbVisualState;
  orbOpen?: boolean;
  personaMode?: PersonaMode;
  xpStats?: XPStats | null;
  scratchpadOpen?: boolean;
  ambientOpen?: boolean;
  ambientPlaying?: boolean;
  /** Running countdowns; the nearest one is shown. */
  timers?: ReminderItem[];
  onOpenTimers?: () => void;
  onSelectPersonaMode?: (mode: PersonaMode) => void;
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
      className={`aether-tip rounded-full p-2 lit-tint/8 hover:text-fg ${
        options.pressed || options.current || options.expanded ? "text-accent-text" : "text-muted"
      } ${options.wide ? "hidden sm:block" : ""}`}
    >
      {icon}
    </button>
  );
  return (
    <header className="relative z-30 grid h-13 shrink-0 grid-cols-[minmax(max-content,1fr)_auto_minmax(max-content,1fr)] items-center gap-3 border-b border-edge px-3 sm:px-4">
      <div className="flex items-center gap-2.5">
        <AetherBrandMark size={22} state={orbLook} />
        <p data-testid="workspace-title" className="text-sm font-semibold whitespace-nowrap">
          {TITLES[view]}
        </p>
        {view === "assistant" && onSelectPersonaMode && (
          // The arrow has its own padding, so it never covers the name of the mode, however long it is.
          <span className="relative hidden shrink-0 sm:block">
            <select
              aria-label="Osobowość"
              data-testid="persona-switcher"
              value={personaMode ?? "protocol"}
              onChange={(e) => onSelectPersonaMode(e.target.value as PersonaMode)}
              className="appearance-none rounded-full border border-edge bg-surface py-1 pr-7 pl-3 text-[11px] whitespace-nowrap text-fg hover:border-edge-strong"
            >
              {PERSONA_MODES.map((mode) => (
                <option key={mode.value} value={mode.value}>
                  {mode.label}
                </option>
              ))}
            </select>
            <ChevronIcon className="pointer-events-none absolute top-1/2 right-2.5 h-3 w-3 -translate-y-1/2 text-muted" />
          </span>
        )}
      </div>

      <div data-testid="header-tools" className="flex items-center gap-0.5">
        {onNewChat && tool("Nowa rozmowa", <NewChatIcon />, onNewChat)}
        {onHideChat && tool("Ukryj rozmowę", <HideIcon />, onHideChat, { testId: "dismiss-chat-btn" })}
        <button
          type="button"
          aria-label="Paleta poleceń (Ctrl+K)"
          onClick={onOpenPalette}
          className="mx-1 flex items-center gap-2 rounded-full border border-edge bg-tint/4 px-3 py-1.5 text-[11px] text-muted lit-tint/4 lit-ring-edge-strong hover:text-fg"
        >
          <CommandIcon />
          <span className="hidden md:inline">Szukaj</span>
          <kbd className="hidden font-mono sm:inline">Ctrl+K</kbd>
        </button>
        {onToggleScratchpad &&
          tool("Szybka karteczka (/karteczka)", <ClipboardIcon />, onToggleScratchpad, {
            pressed: Boolean(scratchpadOpen),
            testId: "header-scratchpad-btn",
          })}
        {onToggleAmbient &&
          tool("Dźwięki skupienia", <SpeakerIcon />, onToggleAmbient, {
            pressed: Boolean(ambientOpen || ambientPlaying),
            testId: "header-ambient-btn",
          })}
        {ENABLE_AETHER_SPACE &&
          tool("AetherSpace", <CubeIcon />, () => onNavigate("aetherspace"), { current: view === "aetherspace", wide: true })}
        {tool("Pływający Orb", <PopOutIcon />, onFloatingOrb, { testId: "enter-floating-orb-btn", wide: true })}
        {onToggleEyes && tool("Oczy Orba", <EyeIcon />, onToggleEyes, { pressed: eyesEnabled, testId: "header-eyes-btn", wide: true })}
        {onToggleDnd && tool("Nie przeszkadzać", <MoonIcon />, onToggleDnd, { pressed: Boolean(dnd?.active), testId: "header-dnd-btn" })}
        {onToggleOrb && tool("Panel Orba", <OrbIcon />, onToggleOrb, { expanded: Boolean(orbOpen), testId: "orb-dock-toggle" })}
        {bell}
      </div>

      <div className="flex items-center justify-end gap-2">
        {onOpenTimers && <TimerPill timers={timers} onOpen={onOpenTimers} />}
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
