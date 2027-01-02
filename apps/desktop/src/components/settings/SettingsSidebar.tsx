import type { KeyboardEvent } from "react";
import { ENABLE_AETHER_SPACE } from "../../config/features";
import { StatusDot, type Health } from "./ui";

export const SETTINGS_TABS = [
  {
    id: "general",
    label: "Ogólne i Orb",
    description: "Autostart, motyw i akcent, pływający Orb, skróty, schowek, kopia danych i awaryjne zatrzymanie.",
  },
  {
    id: "ai",
    label: "AI / Gemini",
    description: "Klucz API, model, test połączenia i zużycie w tej sesji.",
  },
  {
    id: "voice",
    label: "Głos i Audio",
    description: "Głos lektora i jego efekt, czytanie odpowiedzi, mikrofon i lokalne wybudzanie.",
  },
  {
    id: "vision",
    label: ENABLE_AETHER_SPACE ? "Wzrok i AR" : "Wzrok i kamera",
    description: ENABLE_AETHER_SPACE
      ? "Analiza ekranu na żądanie, przestrzeń AetherSpace i sterowanie dłonią."
      : "Analiza ekranu na żądanie (OCR) i sterowanie dłonią (Hand Steering).",
  },
  {
    id: "automation",
    label: "Automatyzacje",
    description: "Sceny, układy okien, reguły aktywnego okna i aktywne timery.",
  },
  {
    id: "memory",
    label: "Pamięć i Playbooki",
    description: "Przeszukiwane foldery, zapamiętane informacje i wyuczone procedury.",
  },
  {
    id: "permissions",
    label: "Uprawnienia",
    description: "Poziomy ryzyka R0–R4, sesja zaufana i lista narzędzi.",
  },
  {
    id: "plugins",
    label: "Wtyczki",
    description: "Wbudowane i własne wtyczki: wyszukiwanie, bezpieczne włączanie oraz fabryka.",
  },
  {
    id: "diagnostics",
    label: "Diagnostyka",
    description: "Użycie w ostatnich dniach oraz stan modułów, backendu i środowiska.",
  },
] as const;

export type SettingsTabId = (typeof SETTINGS_TABS)[number]["id"];

/** Plugins have their own place in the main navigation. */
import { AetherBrandMark } from "../AetherBrandMark";

const SIDEBAR_TABS = SETTINGS_TABS.filter((tab) => tab.id !== "plugins");

interface SettingsSidebarProps {
  active: SettingsTabId;
  health: Partial<Record<SettingsTabId, Health>>;
  onSelect: (tab: SettingsTabId) => void;
}

const HEALTH_TEXT: Record<Health, string> = {
  ok: "działa",
  warn: "wymaga uwagi",
  off: "wyłączone",
};

export function SettingsSidebar({ active, health, onSelect }: SettingsSidebarProps) {
  const handleKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (!step) {
      return;
    }
    e.preventDefault();
    const index = SIDEBAR_TABS.findIndex((tab) => tab.id === active);
    const next = SIDEBAR_TABS[(index + step + SIDEBAR_TABS.length) % SIDEBAR_TABS.length];
    onSelect(next.id);
    document.getElementById(`settings-tab-${next.id}`)?.focus();
  };

  return (
    <nav
      aria-label="Kategorie ustawień"
      className="aether-panel-enter shrink-0 border-b border-edge @2xl:w-[176px] @4xl:w-[220px] @2xl:overflow-y-auto @2xl:border-r @2xl:border-b-0"
    >
      <div className="hidden items-center gap-2 border-b border-edge px-3 py-2.5 @2xl:flex">
        <AetherBrandMark size={20} />
        <span data-no-i18n className="text-xs font-semibold tracking-wide text-fg/90">
          AETHER 1.0
        </span>
      </div>
      <div
        role="tablist"
        aria-label="Ustawienia"
        onKeyDown={handleKeyDown}
        className="flex flex-wrap gap-1 p-2 @2xl:flex-col @2xl:flex-nowrap @2xl:p-3"
      >
        {SIDEBAR_TABS.map((tab) => {
          const selected = tab.id === active;
          const tabHealth = health[tab.id];
          return (
            <button
              key={tab.id}
              id={`settings-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls="settings-panel"
              tabIndex={selected ? 0 : -1}
              data-testid={`settings-tab-${tab.id}`}
              onClick={() => onSelect(tab.id)}
              className={`relative isolate flex shrink-0 items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-[13px] whitespace-nowrap transition focus-visible:outline-2 focus-visible:outline-accent ${
                selected ? "font-medium text-fg" : "lit-tint/4 text-muted hover:text-fg"
              }`}
            >
              <span
                aria-hidden="true"
                className={`absolute inset-0 -z-10 rounded-lg bg-tint/8 transition-opacity ${selected ? "" : "opacity-0"}`}
              >
                <span className="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-accent @2xl:inset-x-auto @2xl:inset-y-2 @2xl:left-0 @2xl:h-auto @2xl:w-[3px]" />
              </span>
              {tab.label}
              {tabHealth && (
                <span title={HEALTH_TEXT[tabHealth]} data-health={tabHealth}>
                  <StatusDot health={tabHealth} />
                </span>
              )}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
