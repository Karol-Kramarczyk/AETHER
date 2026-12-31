import type { ReactNode } from "react";
import type { AppView, PluginRecord } from "../types/system";
import { ChatIcon, ClockIcon, GearIcon, PlugIcon } from "./icons";

export interface RailStatus {
  label: string;
  tone: "ok" | "info" | "warn" | "danger";
  title: string;
}

const TONE = { ok: "bg-ok", info: "bg-info", warn: "bg-warn", danger: "bg-danger" };
/** Samples from before the built-in catalogue; they are listed, but not counted as a part of it. */
const OLDER_PLUGINS = new Set(["pomodoro-timer", "text-utils", "workspace-notes"]);

/** The narrow column on the left: where to go, and one status at the bottom. */
export function NavRail({
  view,
  plugins,
  installedExtensionsCount,
  enabledExtensionsCount,
  status,
  onNavigate,
}: {
  view: AppView;
  plugins: PluginRecord[] | null;
  installedExtensionsCount?: number;
  enabledExtensionsCount?: number;
  status: RailStatus;
  onNavigate: (view: AppView) => void;
}) {
  const older = plugins?.filter((plugin) => OLDER_PLUGINS.has(plugin.id)).length ?? 0;
  const count = (plugins?.length ?? 0) - older;
  const enabledPlugins = plugins?.filter((plugin) => plugin.enabled).length ?? 0;
  const hasStoreCounts = installedExtensionsCount !== undefined;
  const totalEnabled = (enabledExtensionsCount ?? 0) + enabledPlugins;
  const badgeCount = hasStoreCounts ? (totalEnabled > 0 ? totalEnabled : installedExtensionsCount) : count;
  const pluginsTitle = hasStoreCounts
    ? `Zainstalowane rozszerzenia: ${installedExtensionsCount} · włączone: ${totalEnabled}`
    : plugins
      ? `Dostępne wtyczki: ${count}${older ? ` (i starsze: ${older})` : ""} · włączone: ${enabledPlugins}`
      : undefined;

  const item = (id: AppView, label: string, icon: ReactNode, title?: string, badge?: number) => (
    <button
      type="button"
      aria-label={label}
      title={title}
      aria-current={view === id ? "page" : undefined}
      onClick={() => onNavigate(id)}
      className={`relative isolate flex w-full flex-col items-center gap-1 rounded-2xl py-[11px] text-[11px] [--press:0.97] ${
        view === id ? "text-fg" : "lit-tint/5 text-muted hover:text-fg"
      }`}
    >
      <span
        aria-hidden="true"
        className={`absolute inset-0 -z-10 rounded-2xl border border-accent/30 bg-accent/10 transition-opacity ${view === id ? "" : "opacity-0"}`}
      />
      <span className={`relative *:h-5 *:w-5 ${view === id ? "text-accent-text" : ""}`}>
        {icon}
        {badge ? (
          <span
            data-testid="plugins-badge"
            className="absolute -top-2 left-3 flex !h-4 !w-auto min-w-4 items-center justify-center rounded-full border border-edge-strong bg-menu px-1 text-[9px] leading-none font-semibold text-accent-text"
          >
            {badge}
          </span>
        ) : null}
      </span>
      {label}
    </button>
  );

  return (
    <div className="z-30 flex w-16 shrink-0 flex-col items-center justify-between gap-3 overflow-y-auto border-r border-edge p-1.5 py-3 [scrollbar-width:none] sm:w-20 sm:px-2">
      <nav aria-label="Główna nawigacja" className="w-full space-y-1.5">
        {item("assistant", "Czat", <ChatIcon />)}
        {item("plugins", "Wtyczki", <PlugIcon />, pluginsTitle, badgeCount)}
        {item("activity", "Historia", <ClockIcon />, "Rozmowy, pliki i dziennik zadań")}
      </nav>
      <div className="w-full space-y-2">
        {item("settings", "Ustawienia", <GearIcon />)}
        <p
          data-testid="rail-status"
          title={status.title}
          className="flex items-center justify-center gap-1 text-center text-[10px] leading-tight text-muted"
        >
          <span aria-hidden="true" className={`h-1.5 w-1.5 shrink-0 rounded-full ${TONE[status.tone]}`} />
          <span className="min-w-0">{status.label}</span>
        </p>
      </div>
    </div>
  );
}
