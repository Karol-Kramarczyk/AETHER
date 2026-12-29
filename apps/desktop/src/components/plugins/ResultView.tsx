import { useState, type ReactNode } from "react";
import { DataList, SECONDARY_BUTTON } from "../settings/ui";

type Row = Record<string, unknown>;

const LABELS: Record<string, string> = {
  accents: "Akcenty", addresses: "Adresy", ahead: "Do wypchnięcia", author: "Autor", bar_seconds: "Takt (s)",
  bed_c: "Stół (°C)", bed_target_c: "Stół, cel (°C)", behind: "Do pobrania", branch: "Gałąź", changes: "Zmiany",
  characters: "Znaki", characters_without_spaces: "Znaki bez spacji", commits: "Ostatnie commity", count: "Liczba",
  cpu_percent: "Procesor (%)", current: "Teraz", date: "Data", day: "Dzień", days: "Kolejne dni", description: "Opis",
  disk: "Dysk", disks: "Dyski", download_kb_s: "Pobieranie (KB/s)", elapsed: "Czas druku", end: "Koniec",
  error: "Błąd", errors: "Błędy kanałów", eta: "Przewidywany koniec", excerpt: "Skrót", feed_count: "Kanały",
  feels_like_c: "Odczuwalna (°C)", file: "Plik", free_gb: "Wolne (GB)", gpu: "Karta graficzna", groups: "Grupy",
  hash: "Commit", hex: "HEX", hsl: "HSL", humidity_percent: "Wilgotność (%)", items: "Wpisy", lines: "Wiersze",
  link: "Adres", local: "Czas lokalny", match: "Dopasowanie", matches: "Dopasowania", max_c: "Maks. (°C)",
  min_c: "Min. (°C)", name: "Nazwa", network: "Sieć", next_24h: "Najbliższe 24 godziny", nozzle_c: "Głowica (°C)",
  nozzle_target_c: "Głowica, cel (°C)", path: "Ścieżka", pid: "PID", place: "Miejsce", port: "Port", ports: "Porty",
  process: "Program", progress_percent: "Postęp (%)", protected: "Ochrona", published: "Opublikowano",
  quantity: "Wielkość", rain_percent: "Opady (%)", ram: "RAM", ram_mb: "RAM (MB)", remaining: "Zostało",
  repositories: "Repozytoria", result: "Wynik", rgb: "RGB", source: "Kanał", start: "Początek", state: "Stan",
  subject: "Opis", temperature_c: "Temperatura (°C)", temperatures: "Temperatury", time: "Godzina", title: "Tytuł",
  top_cpu: "Najwięcej procesora", top_ram: "Najwięcej RAM-u", total_gb: "Razem (GB)", unit: "Jednostka",
  unix: "Czas Unix (s)", unix_ms: "Czas Unix (ms)", untracked: "Nowe pliki", upload_kb_s: "Wysyłanie (KB/s)",
  uptime: "Czas pracy", used_gb: "Zajęte (GB)", used_percent: "Zajęte (%)", utc: "UTC", valid: "Poprawny",
  vram_total_mb: "VRAM, razem (MB)", vram_used_mb: "VRAM, zajęte (MB)",
  wind_kmh: "Wiatr (km/h)", words: "Słowa",
};
const HIDDEN = new Set(["summary", "content", "privacy_note", "from_cache", "has_upstream"]);

const labelOf = (key: string) => LABELS[key] ?? key.replace(/_/g, " ");
const isRow = (value: unknown): value is Row => typeof value === "object" && value !== null && !Array.isArray(value);
const isEmpty = (value: unknown) => value === null || value === undefined || value === "" || (Array.isArray(value) && value.length === 0);

function scalar(value: unknown): string {
  if (typeof value === "boolean") {
    return value ? "tak" : "nie";
  }
  if (typeof value === "number") {
    return value.toLocaleString("pl-PL", { maximumFractionDigits: 10, useGrouping: false });
  }
  if (Array.isArray(value)) {
    return value.map(scalar).join(", ");
  }
  return isRow(value) ? JSON.stringify(value) : String(value ?? "–");
}

export type RowAction = (section: string, row: Row) => ReactNode;

function Table({ section, rows, rowAction }: { section: string; rows: Row[]; rowAction?: RowAction }) {
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))].filter((key) =>
    rows.some((row) => !isEmpty(row[key]))
  );
  const actions = rows.map((row) => rowAction?.(section, row));
  return (
    <div className="max-h-72 overflow-auto rounded-lg bg-white/4">
      <table className="w-full text-left text-[11px]">
        <thead className="sticky top-0 bg-[#17181E] text-[#F2F2F5]/55">
          <tr>
            {columns.map((key) => (
              <th key={key} className="px-2.5 py-1.5 font-normal whitespace-nowrap">
                {labelOf(key)}
              </th>
            ))}
            {actions.some(Boolean) && (
              <th>
                <span className="sr-only">Akcje</span>
              </th>
            )}
          </tr>
        </thead>
        <tbody className="divide-y divide-white/6">
          {rows.map((row, index) => (
            <tr key={index}>
              {columns.map((key) => (
                <td key={key} className="max-w-72 px-2.5 py-1.5 break-words tabular-nums select-text">
                  {isEmpty(row[key]) ? "–" : scalar(row[key])}
                </td>
              ))}
              {actions[index] && <td className="px-2 py-1 text-right">{actions[index]}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Section({ name, value, rowAction }: { name: string; value: unknown; rowAction?: RowAction }) {
  if (Array.isArray(value) && value.every(isRow)) {
    const nested = value.some((row) => Object.values(row).some((item) => Array.isArray(item) && item.some(isRow)));
    return nested ? (
      <div className="space-y-3">
        {value.map((row, index) => (
          <div key={index} className="rounded-lg border border-white/8 p-3">
            <Fields data={row} rowAction={rowAction} />
          </div>
        ))}
      </div>
    ) : (
      <Table section={name} rows={value} rowAction={rowAction} />
    );
  }
  return isRow(value) ? <Fields data={value} rowAction={rowAction} /> : null;
}

function Fields({ data, rowAction }: { data: Row; rowAction?: RowAction }) {
  const shown = Object.entries(data).filter(([key, value]) => !HIDDEN.has(key) && !isEmpty(value));
  const isSection = (value: unknown) => isRow(value) || (Array.isArray(value) && value.some(isRow));
  const simple = shown.filter(([, value]) => !isSection(value));
  return (
    <div className="space-y-3">
      {simple.length > 0 && <DataList items={simple.map(([key, value]) => [labelOf(key), scalar(value)])} />}
      {shown
        .filter(([, value]) => isSection(value))
        .map(([key, value]) => (
          <div key={key} className="space-y-1.5">
            <p className="text-[11px] text-[#F2F2F5]/55">{labelOf(key)}</p>
            <Section name={key} value={value} rowAction={rowAction} />
          </div>
        ))}
    </div>
  );
}

export function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  return (
    <button
      type="button"
      onClick={() =>
        void navigator.clipboard.writeText(text).then(
          () => setState("copied"),
          () => setState("failed")
        )
      }
      className={SECONDARY_BUTTON}
    >
      {{ idle: "Kopiuj", copied: "Skopiowano", failed: "Nie udało się skopiować" }[state]}
    </button>
  );
}

/** Readable view of any tool result: summary, text to copy, fields and tables. */
export function ResultView({ result, rowAction }: { result: Row; rowAction?: RowAction }) {
  const summary = typeof result.summary === "string" ? result.summary : null;
  const content = typeof result.content === "string" ? result.content : null;
  const color = typeof result.hex === "string" ? result.hex : null;
  return (
    <div data-testid="plugin-result" className="space-y-3">
      {summary && (
        <p className="flex items-center gap-2 leading-relaxed font-medium select-text">
          {color && (
            <span aria-hidden="true" className="h-5 w-5 rounded border border-white/20" style={{ background: color }} />
          )}
          {summary}
        </p>
      )}
      {content !== null && (
        <>
          <pre className="max-h-72 overflow-auto rounded-lg bg-[#0B0C10] p-3 font-mono text-[11px] break-all whitespace-pre-wrap select-text">
            {content}
          </pre>
          <CopyButton key={content} text={content} />
        </>
      )}
      <Fields data={result} rowAction={rowAction} />
      {typeof result.privacy_note === "string" && (
        <p className="text-[11px] text-[#F2F2F5]/50">{result.privacy_note}</p>
      )}
    </div>
  );
}
