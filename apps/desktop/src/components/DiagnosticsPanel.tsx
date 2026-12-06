import type { DiagnosticsResponse, StatusResponse } from "../types/system";

interface DiagnosticsPanelProps {
  expanded: boolean;
  onToggle: () => void;
  onRefresh: () => void;
  loading: boolean;
  errorMessage: string | null;
  status: StatusResponse | null;
  diagnostics: DiagnosticsResponse | null;
}

export function DiagnosticsPanel({
  expanded,
  onToggle,
  onRefresh,
  loading,
  errorMessage,
  status,
  diagnostics,
}: DiagnosticsPanelProps) {
  return (
    <section
      aria-label="Diagnostyka systemu"
      className="w-full max-w-xl rounded-2xl border border-white/10 bg-[#191A20] p-4 shadow-lg"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span
            className={`h-2.5 w-2.5 rounded-full ${
              errorMessage
                ? "bg-[#E05A6D]"
                : status
                  ? "bg-[#9275E8]"
                  : "bg-[#F2F2F5]/40"
            }`}
          />
          <span className="text-sm font-medium text-[#F2F2F5]">
            {errorMessage
              ? "Backend rozłączony"
              : status
                ? `Backend aktywny (${status.host}:${status.port})`
                : "Sprawdzanie połączenia..."}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="rounded-lg border border-white/10 bg-[#101114] px-3 py-1.5 text-xs font-medium text-[#F2F2F5]/85 transition hover:border-[#9275E8]/60 hover:text-[#F2F2F5] disabled:opacity-50"
          >
            {loading ? "Sprawdzanie..." : "Odśwież"}
          </button>
          <button
            type="button"
            onClick={onToggle}
            aria-expanded={expanded}
            className="rounded-lg border border-[#9275E8]/40 bg-[#9275E8]/15 px-3 py-1.5 text-xs font-medium text-[#F2F2F5] transition hover:bg-[#9275E8]/25"
          >
            {expanded ? "Zwiń diagnostykę" : "Rozwiń diagnostykę"}
          </button>
        </div>
      </div>

      {errorMessage && (
        <p
          role="alert"
          className="mt-3 rounded-lg border border-[#E05A6D]/30 bg-[#E05A6D]/10 px-3 py-2 text-xs text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}

      {expanded && (
        <div className="mt-4 space-y-4 border-t border-white/10 pt-4 text-xs">
          {status && (
            <div className="grid grid-cols-2 gap-2 rounded-xl bg-[#101114] p-3 text-[#F2F2F5]/80 sm:grid-cols-3">
              <div>
                <span className="block text-[#F2F2F5]/45">Wersja</span>
                <span className="font-medium text-[#F2F2F5]">{status.version}</span>
              </div>
              <div>
                <span className="block text-[#F2F2F5]/45">Czas pracy</span>
                <span className="font-medium text-[#F2F2F5]">{status.uptime_seconds} s</span>
              </div>
              <div className="col-span-2 sm:col-span-1">
                <span className="block text-[#F2F2F5]/45">SQLite</span>
                <span className="font-medium text-[#F2F2F5]">
                  {status.database.exists
                    ? `${status.database.sqlite_version} (${status.database.event_count} zdarzeń)`
                    : "Nieutworzona"}
                </span>
              </div>
            </div>
          )}

          {diagnostics && (
            <>
              <div>
                <h2 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#F2F2F5]/50">
                  Środowisko lokalne
                </h2>
                <ul className="space-y-1.5">
                  {diagnostics.tools.map((tool) => (
                    <li
                      key={tool.name}
                      className="flex items-center justify-between gap-3 rounded-lg bg-[#101114] px-3 py-2"
                    >
                      <div className="min-w-0">
                        <span className="font-medium uppercase text-[#F2F2F5]">{tool.name}</span>
                        <span className="ml-2 truncate text-[#F2F2F5]/55">
                          {tool.version ?? tool.details ?? "Brak informacji"}
                        </span>
                      </div>
                      <span
                        className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          tool.available
                            ? "bg-[#9275E8]/20 text-[#C5B4FA]"
                            : "bg-white/5 text-[#F2F2F5]/50"
                        }`}
                      >
                        {tool.available ? "Dostępne" : "Brak"}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>

              <p className="text-[11px] text-[#F2F2F5]/45">
                Baza danych: <code className="text-[#F2F2F5]/75">{diagnostics.database.db_path}</code>
              </p>
            </>
          )}

          {!status && !diagnostics && !errorMessage && (
            <p className="text-[#F2F2F5]/55">Trwa pobieranie danych diagnostycznych...</p>
          )}
        </div>
      )}
    </section>
  );
}
