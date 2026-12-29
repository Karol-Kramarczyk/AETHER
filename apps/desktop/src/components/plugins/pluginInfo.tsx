import type { ReactNode } from "react";
import type { PluginCategory, PluginRecord } from "../../types/system";

const PATHS: Record<string, string> = {
  git: "M6 5.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Zm0 0v9m0 0a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3Zm8-6a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Zm0 0c0 3-4 3-8 4.5",
  plug: "M7 2.5v4M13 2.5v4M5 6.5h10V10a5 5 0 0 1-10 0V6.5ZM10 15v3",
  braces: "M8 3H7a2 2 0 0 0-2 2v2.5A2.5 2.5 0 0 1 3 10a2.5 2.5 0 0 1 2 2.5V15a2 2 0 0 0 2 2h1M12 3h1a2 2 0 0 1 2 2v2.5a2.5 2.5 0 0 0 2 2.5 2.5 2.5 0 0 0-2 2.5V15a2 2 0 0 1-2 2h-1",
  calculator: "M5.5 3h9A1.5 1.5 0 0 1 16 4.5v11a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 4 15.5v-11A1.5 1.5 0 0 1 5.5 3ZM7 6h6v2H7V6ZM7 11h.01M10 11h.01M13 11h.01M7 14h.01M10 14h.01M13 14h.01",
  cloud: "M6 15.5a3.5 3.5 0 0 1-.4-7A5 5 0 0 1 15 9.6a3 3 0 0 1-.5 5.9H6Z",
  activity: "M2.5 10.5H6l2.2-6 3.6 11 2.2-5h3.5",
  note: "M5.5 3h9A1.5 1.5 0 0 1 16 4.5V12l-5 5H5.5A1.5 1.5 0 0 1 4 15.5v-11A1.5 1.5 0 0 1 5.5 3ZM11 17v-5h5M7 7h6M7 10h3",
  target: "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM10 6.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7ZM10 10h.01",
  music: "M8 15V5l8-2v10M8 15a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM16 13a2 2 0 1 1-4 0 2 2 0 0 1 4 0Z",
  printer: "M4 3v14h12V3M4 5.5h12M10 5.5v3l-1.2 1.5h2.4L10 8.5M7 14h6v-2H7v2Z",
  cube: "m10 2.8 6.2 3.6v7.2L10 17.2l-6.2-3.6V6.4L10 2.8ZM3.8 6.4 10 10l6.2-3.6M10 10v7.2",
  rss: "M4 4a12 12 0 0 1 12 12M4 9a7 7 0 0 1 7 7M5 15.5h.01",
};
const DEFAULT_PATH = "M8 4a2 2 0 1 1 4 0v1.5h3.5V9H14a2 2 0 1 0 0 4h1.5v3.5h-11V13H6a2 2 0 1 0 0-4H4.5V5.5H8V4Z";

export function PluginIcon({ name }: { name?: string | null }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-5 w-5"
    >
      <path d={(name && PATHS[name]) || DEFAULT_PATH} />
    </svg>
  );
}

export type PluginFilter = "all" | PluginCategory | "enabled";

export const PLUGIN_FILTERS: Array<{ id: PluginFilter; label: string }> = [
  { id: "all", label: "Wszystkie" },
  { id: "dev", label: "Deweloperskie" },
  { id: "system", label: "System" },
  { id: "productivity", label: "Produktywność" },
  { id: "hobby", label: "Hobby i Studio" },
  { id: "network", label: "Sieć" },
  { id: "enabled", label: "Aktywne" },
];

export interface PermissionBadge {
  label: string;
  title: string;
  consent?: boolean;
}

/** What a plugin can do at most, in the words shown on its card. */
export function permissionBadges(plugin: PluginRecord): PermissionBadge[] {
  const risks = new Set([plugin.risk_level, ...plugin.tools.map((tool) => tool.risk_level ?? plugin.risk_level)]);
  const badges: PermissionBadge[] = [];
  if (plugin.permissions.network) {
    badges.push({ label: "R1 sieć", title: "Łączy się z internetem albo urządzeniem w sieci domowej." });
  } else {
    badges.push({ label: "R0 offline", title: "Nie ma dostępu do sieci." });
    if (risks.has("R1")) {
      badges.push({ label: "R1 lokalne", title: "Zapisuje dane w lokalnej bazie AETHER-a albo ustawia timer." });
    }
  }
  for (const level of ["R2", "R3"] as const) {
    if (risks.has(level)) {
      badges.push({ label: `${level} zgoda`, title: "Część działań za każdym razem pyta o zgodę.", consent: true });
    }
  }
  return badges;
}

const SERVICE_TEXT: Record<string, string> = {
  "git.pulse": "odczytuje stan wskazanych przez Ciebie repozytoriów (bez fetch i push)",
  "ports.list": "odczytuje listę zajętych portów i nazwy programów",
  "ports.kill": "może zakończyć program zajmujący port, zawsze po zgodzie R2",
  "weather.forecast": "wysyła nazwę miejscowości i jej przybliżone współrzędne do Open-Meteo",
  "system.snapshot": "odczytuje obciążenie procesora, RAM-u, dysków, sieci i karty graficznej",
  "notes.search": "odczytuje notatki z lokalnej bazy",
  "notes.save": "zapisuje notatki w lokalnej bazie",
  "notes.pin": "przypina notatki",
  "notes.trash": "przenosi notatki do kosza",
  "notes.export": "zapisuje nowy plik .md w folderze roboczym",
  "focus.start": "ustawia timer i zapisuje sesję skupienia",
  "focus.stop": "kończy sesję skupienia",
  "focus.stats": "odczytuje historię sesji skupienia",
  "klipper.status": "czyta stan drukarki pod prywatnym adresem w sieci domowej; niczym nie steruje",
  "cube.save": "zapisuje czasy ułożeń",
  "cube.undo": "usuwa ostatni czas",
  "cube.session": "odczytuje czasy sesji",
  "rss.fetch": "pobiera wskazane przez Ciebie kanały RSS",
  "rss.summary": "po zgodzie R2 wysyła tytuły i skróty wpisów do Google Gemini",
};

/** Plain-language list shown before the user accepts a plugin. */
export function riskSummary(plugin: PluginRecord): string[] {
  const { filesystem, network, admin, host_services: services = [] } = plugin.permissions;
  const lines = services.map((service) => SERVICE_TEXT[service] ?? service);
  if (network && services.length === 0) {
    lines.push("łączy się z siecią");
  }
  if (!network) {
    lines.push("nie ma dostępu do sieci");
  }
  if (filesystem.read.length > 0) {
    lines.push(`czyta pliki: ${filesystem.read.join(", ")}`);
  }
  if (filesystem.write.length > 0) {
    lines.push(`zapisuje pliki: ${filesystem.write.join(", ")}`);
  }
  if (admin) {
    lines.push("wymaga uprawnień administratora");
  }
  return lines;
}

export function Notice({ tone = "error", children }: { tone?: "error" | "info"; children: ReactNode }) {
  return tone === "error" ? (
    <p role="alert" className="rounded-lg bg-[#E05A6D]/12 px-3 py-2 text-[#F4A6B0]">
      {children}
    </p>
  ) : (
    <p role="status" className="rounded-lg bg-white/6 px-3 py-2 text-[#F2F2F5]/80">
      {children}
    </p>
  );
}
