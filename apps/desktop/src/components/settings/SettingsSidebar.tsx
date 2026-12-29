import type { KeyboardEvent } from "react";
import { StatusDot, type Health } from "./ui";

export const SETTINGS_TABS = [
  {
    id: "general",
    label: "Ogólne i Orb",
    description: "Autostart, kolor akcentu, pływający Orb, skróty, schowek, kopia danych i awaryjne zatrzymanie.",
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
    label: "Wzrok i AR",
    description: "Analiza ekranu na żądanie, przestrzeń AetherSpace i sterowanie dłonią.",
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
    const index = SETTINGS_TABS.findIndex((tab) => tab.id === active);
    const next = SETTINGS_TABS[(index + step + SETTINGS_TABS.length) % SETTINGS_TABS.length];
    onSelect(next.id);
    document.getElementById(`settings-tab-${next.id}`)?.focus();
  };

  return (
    <nav
      aria-label="Kategorie ustawień"
      className="shrink-0 border-b border-white/8 bg-[#0C0D11] md:w-[232px] md:overflow-y-auto md:border-r md:border-b-0"
    >
      <div
        role="tablist"
        aria-label="Ustawienia"
        onKeyDown={handleKeyDown}
        className="flex gap-1 overflow-x-auto p-2 [scrollbar-width:none] md:flex-col md:overflow-x-visible md:p-3"
      >
        {SETTINGS_TABS.map((tab) => {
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
              className={`relative flex shrink-0 items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-[13px] whitespace-nowrap transition focus-visible:outline-2 focus-visible:outline-accent ${
                selected
                  ? "bg-white/8 font-medium text-white"
                  : "text-[#F2F2F5]/65 hover:bg-white/4 hover:text-[#F2F2F5]"
              }`}
            >
              {selected && (
                <span
                  aria-hidden="true"
                  className="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-accent md:inset-x-auto md:inset-y-2 md:left-0 md:h-auto md:w-[3px]"
                />
              )}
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
