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
  globe: "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM3 10h14M10 3c2.5 2 3.2 4.5 3.2 7s-.7 5-3.2 7c-2.5-2-3.2-4.5-3.2-7s.7-5 3.2-7",
  database: "M4 5.5c0-1.4 2.7-2.5 6-2.5s6 1.1 6 2.5S13.3 8 10 8 4 6.9 4 5.5Zm0 0v9C4 15.9 6.7 17 10 17s6-1.1 6-2.5v-9M4 10c0 1.4 2.7 2.5 6 2.5s6-1.1 6-2.5",
  folder: "M3 5.5A1.5 1.5 0 0 1 4.5 4H8l1.5 2h6A1.5 1.5 0 0 1 17 7.5v7a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 3 14.5v-9Z",
  qr: "M3.5 3.5H8V8H3.5V3.5ZM12 3.5h4.5V8H12V3.5ZM3.5 12H8v4.5H3.5V12ZM12 12h1.5M16.5 12v2M12 14.5v2M14.5 16.5h2",
  layers: "m10 3 7 3.5-7 3.5-7-3.5L10 3ZM3 10l7 3.5 7-3.5M3 13.5 10 17l7-3.5",
  cards: "M6.5 6.5h9A1.5 1.5 0 0 1 17 8v7a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 5 15V8a1.5 1.5 0 0 1 1.5-1.5ZM3 13V5a1.5 1.5 0 0 1 1.5-1.5h9",
  send: "M17 3 9 11M17 3l-5 14-3-6-6-3 14-5Z",
  flame: "M10 17a5 5 0 0 1-5-5c0-3 2.5-4 3-8 2.5 1 3.5 3 3.5 5 .8-.4 1.3-1 1.5-2 1.3 1.3 2 3 2 5a5 5 0 0 1-5 5Z",
  scroll: "M5 3.5h10v13H5v-13ZM7.5 7h5M7.5 10h5M7.5 13h3",
  calendar: "M4.5 5h11A1.5 1.5 0 0 1 17 6.5v8a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 3 14.5v-8A1.5 1.5 0 0 1 4.5 5ZM3 9h14M7 3v3.5M13 3v3.5",
  markdown: "M3.5 5h13A1.5 1.5 0 0 1 18 6.5v7a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 2 13.5v-7A1.5 1.5 0 0 1 3.5 5ZM5 12.5v-5l2.2 2.5 2.3-2.5v5M13.5 7.5v5m0 0-1.8-2m1.8 2 1.8-2",
  copies: "M7 3h7.5A1.5 1.5 0 0 1 16 4.5V13M5.5 6h6A1.5 1.5 0 0 1 13 7.5v8a1.5 1.5 0 0 1-1.5 1.5h-6A1.5 1.5 0 0 1 4 15.5v-8A1.5 1.5 0 0 1 5.5 6Z",
  quill: "M4 16.5c1-6 4.5-11.5 12.5-13-.5 6-4 10-9.5 10M4 16.5 10 9.5",
  page: "M5.5 3h6L16 7.5v8a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 4 15.5v-11A1.5 1.5 0 0 1 5.5 3ZM11 3v5h5M7 11h2.5M7 14h2.5M12 11h1.5M12 14h1.5",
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
  { id: "enabled", label: "Włączone" },
  { id: "productivity", label: "Produktywność" },
  { id: "dev", label: "Deweloperskie" },
  { id: "network", label: "Sieć" },
  { id: "hobby", label: "Hobby i Studio" },
  { id: "system", label: "System" },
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
  "net.status": "odczytuje nazwy i lokalne adresy kart sieciowych",
  "net.measure": "łączy się z hostami z ustawień wtyczki, aby zmierzyć czas DNS i połączenia",
  "sqlite.tables": "odczytuje strukturę wskazanych przez Ciebie baz SQLite, tylko do odczytu",
  "sqlite.query": "wykonuje pojedyncze zapytania SELECT; zapis i zmiany są zablokowane",
  "files.preview": "odczytuje nazwy, rozmiary i sumy kontrolne plików we wskazanych folderach",
  "files.move": "przenosi pliki według podglądu, zawsze po zgodzie R2",
  "files.undo": "cofa ostatnie przeniesienie, zawsze po zgodzie R2",
  "duplicates.scan": "odczytuje nazwy, rozmiary i sumy kontrolne plików we wskazanych folderach",
  "duplicates.quarantine": "przenosi zaznaczone kopie do podfolderu kwarantanny, zawsze po zgodzie R2",
  "duplicates.undo": "przywraca pliki z kwarantanny, zawsze po zgodzie R2",
  "scribe.status": "odczytuje stan wskazanych przez Ciebie repozytoriów (bez commit i push)",
  "scribe.describe": "opisuje przygotowane zmiany na tym komputerze",
  "scribe.result": "odbiera gotowy opis",
  "scribe.cloud": "po zgodzie R2 wysyła zamaskowane zmiany do Google Gemini",
  "card.sources": "odczytuje listę dokumentów Studia Markdown i notatek roboczych",
  "card.load": "odczytuje wybrany dokument lub notatkę",
  "card.preview": "składa stronę A4 do podglądu",
  "card.save": "zapisuje kartę jako nowy plik we wskazanym folderze",
  "card.open": "otwiera w Windows kartę zapisaną przed chwilą",
  "qr.save": "zapisuje kod jako nowe pliki SVG i PNG (nigdy hasła Wi-Fi)",
  "gcode.files": "odczytuje listę plików G-code we wskazanym folderze",
  "gcode.inspect": "odczytuje wybrany plik G-code; niczym nie steruje",
  "gcode.layer": "odczytuje jedną warstwę do podglądu",
  "cards.overview": "odczytuje talie i statystyki nauki",
  "cards.study": "odczytuje fiszki do powtórki",
  "cards.search": "przeszukuje fiszki w lokalnej bazie",
  "cards.review": "zapisuje oceny odpowiedzi",
  "cards.save": "zapisuje fiszki w lokalnej bazie",
  "cards.remove": "usuwa fiszki",
  "cards.import": "dodaje fiszki z wklejonego tekstu",
  "http.prepare": "sprawdza adres i nagłówki żądania (ochrona SSRF)",
  "http.fetch": "wysyła zapytania GET, HEAD i OPTIONS pod wpisany adres",
  "http.send": "wysyła dane (POST, PUT, PATCH, DELETE), zawsze po zgodzie R2",
  "habits.overview": "odczytuje nawyki z lokalnej bazy",
  "habits.add": "dodaje nawyki",
  "habits.check": "odhacza nawyki",
  "habits.archive": "ukrywa nawyki",
  "log.tail": "odczytuje końcówkę wskazanych przez Ciebie logów; sekrety maskuje",
  "markdown.list": "odczytuje listę dokumentów z lokalnej bazy",
  "markdown.open": "odczytuje dokumenty",
  "markdown.save": "zapisuje dokumenty w lokalnej bazie",
  "markdown.trash": "przenosi dokumenty do kosza",
  "markdown.export": "zapisuje nowy plik .md w folderze roboczym",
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
    <p role="alert" className="rounded-lg bg-danger/12 px-3 py-2 text-danger-text">
      {children}
    </p>
  ) : (
    <p role="status" className="rounded-lg bg-tint/6 px-3 py-2 text-fg/80">
      {children}
    </p>
  );
}
