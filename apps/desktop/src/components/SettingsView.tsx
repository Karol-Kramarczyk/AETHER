import type { DiagnosticsResponse, StatusResponse } from "../types/system";

interface SettingsViewProps {
  status: StatusResponse | null;
  diagnostics: DiagnosticsResponse | null;
  loading: boolean;
  errorMessage: string | null;
  onRefresh: () => void;
}

export function SettingsView({
  status,
  diagnostics,
  loading,
  errorMessage,
  onRefresh,
}: SettingsViewProps) {
  return (
    <section aria-label="Ustawienia i diagnostyka" className="w-full max-w-2xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-[#191A20] p-4">
        <div>
          <h1 className="text-base font-semibold text-[#F2F2F5]">Settings</h1>
          <p className="text-xs text-[#F2F2F5]/55">
            Rzeczywisty stan lokalnego backendu, bazy danych i środowiska
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="rounded-lg border border-[#9275E8]/40 bg-[#9275E8]/15 px-3 py-1.5 text-xs font-medium text-[#F2F2F5] transition hover:bg-[#9275E8]/25 disabled:opacity-50"
        >
          {loading ? "Sprawdzanie..." : "Odśwież diagnostykę"}
        </button>
      </div>

      {errorMessage && (
        <p
          role="alert"
          className="rounded-xl border border-[#E05A6D]/30 bg-[#E05A6D]/10 px-4 py-3 text-xs text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-2xl border border-white/10 bg-[#191A20] p-4 text-xs">
          <h2 className="mb-3 text-[11px] font-semibold uppercase tracking-wider text-[#F2F2F5]/50">
            Backend AETHER
          </h2>
          {status ? (
            <dl className="space-y-2">
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Wersja</dt>
                <dd className="font-medium text-[#F2F2F5]">{status.version}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Adres</dt>
                <dd className="font-medium text-[#F2F2F5]">
                  {status.host}:{status.port}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Czas pracy</dt>
                <dd className="font-medium text-[#F2F2F5]">{status.uptime_seconds} s</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Sesja</dt>
                <dd className="truncate font-mono text-[11px] text-[#F2F2F5]/80">
                  {status.session_id}
                </dd>
              </div>
            </dl>
          ) : (
            <p className="text-[#F2F2F5]/55">Brak połączenia z backendem.</p>
          )}
        </div>

        <div className="rounded-2xl border border-white/10 bg-[#191A20] p-4 text-xs">
          <h2 className="mb-3 text-[11px] font-semibold uppercase tracking-wider text-[#F2F2F5]/50">
            Lokalna baza SQLite
          </h2>
          {status ? (
            <dl className="space-y-2">
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">SQLite / Schemat</dt>
                <dd className="font-medium text-[#F2F2F5]">
                  {status.database.sqlite_version} (v{status.database.schema_version ?? 1})
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Zapisane zadania</dt>
                <dd className="font-medium text-[#F2F2F5]">{status.database.task_count ?? 0}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Zdarzenia / Sesje</dt>
                <dd className="font-medium text-[#F2F2F5]">
                  {status.database.event_count} / {status.database.session_count}
                </dd>
              </div>
              <div>
                <dt className="text-[#F2F2F5]/55">Ścieżka pliku</dt>
                <dd className="mt-1 break-all font-mono text-[11px] text-[#F2F2F5]/80">
                  {status.database.db_path}
                </dd>
              </div>
            </dl>
          ) : (
            <p className="text-[#F2F2F5]/55">Brak danych bazy.</p>
          )}
        </div>
      </div>

      {diagnostics && (
        <div className="rounded-2xl border border-white/10 bg-[#191A20] p-4 text-xs">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[#F2F2F5]/50">
              Środowisko i narzędzia ({diagnostics.platform.system} {diagnostics.platform.machine})
            </h2>
            <span className="text-[11px] text-[#F2F2F5]/45">
              AI lokalne: {diagnostics.readiness.local_ai ? "gotowe" : "nieaktywne (Etap 3)"}
            </span>
          </div>
          <ul className="space-y-1.5">
            {diagnostics.tools.map((tool) => (
              <li
                key={tool.name}
                className="flex items-center justify-between gap-3 rounded-lg bg-[#101114] px-3 py-2"
              >
                <div className="min-w-0">
                  <span className="font-medium uppercase text-[#F2F2F5]">{tool.name}</span>
                  <span className="ml-2 truncate text-[#F2F2F5]/60">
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
      )}
    </section>
  );
}
