import type { ReactNode } from "react";
import type { AppView, DndStatus } from "../types/system";
import { CommandIcon, CubeIcon, EyeIcon, HideIcon, MoonIcon, NewChatIcon, OrbIcon, PopOutIcon } from "./icons";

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
      {/* Never cut: when there is no room, the tools move aside instead. */}
      <p data-testid="workspace-title" className="text-sm font-semibold whitespace-nowrap">
        {TITLES[view]}
      </p>
      <div data-testid="header-tools" className="flex items-center gap-0.5">
        {onNewChat && tool("Nowa rozmowa", <NewChatIcon />, onNewChat)}
        {onHideChat && tool("Ukryj rozmowę", <HideIcon />, onHideChat, { testId: "dismiss-chat-btn" })}
        <button
          type="button"
          aria-label="Paleta poleceń (Ctrl+K)"
          onClick={onOpenPalette}
          className="mx-1.5 flex items-center gap-2 rounded-full border border-edge bg-tint/4 px-3 py-1.5 text-[11px] text-muted hover:border-edge-strong hover:text-fg"
        >
          <CommandIcon />
          <span className="hidden md:inline">Szukaj</span>
          <kbd className="hidden font-mono sm:inline">Ctrl+K</kbd>
        </button>
        {tool("AetherSpace", <CubeIcon />, () => onNavigate("aetherspace"), { current: view === "aetherspace", wide: true })}
        {tool("Pływający Orb", <PopOutIcon />, onFloatingOrb, { testId: "enter-floating-orb-btn", wide: true })}
        {onToggleEyes && tool("Oczy Orba", <EyeIcon />, onToggleEyes, { pressed: eyesEnabled, testId: "header-eyes-btn", wide: true })}
        {onToggleDnd && tool("Nie przeszkadzać", <MoonIcon />, onToggleDnd, { pressed: Boolean(dnd?.active), testId: "header-dnd-btn" })}
        {onToggleOrb && tool("Panel Orba", <OrbIcon />, onToggleOrb, { expanded: Boolean(orbOpen), testId: "orb-dock-toggle" })}
        {bell}
      </div>
    </header>
  );
}
