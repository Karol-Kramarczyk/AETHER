import { useEffect, useState, type FormEvent } from "react";
import type {
  AIStatusResponse,
  DiagnosticsResponse,
  MemoryCategory,
  MemoryListResponse,
  PermissionsStatusResponse,
  RegisteredToolInfo,
  StatusResponse,
} from "../types/system";
import { MemorySettingsCard } from "./MemorySettingsCard";

interface SettingsViewProps {
  status: StatusResponse | null;
  diagnostics: DiagnosticsResponse | null;
  aiStatus: AIStatusResponse | null;
  permissionsStatus: PermissionsStatusResponse | null;
  registeredTools: RegisteredToolInfo[];
  memoryData: MemoryListResponse | null;
  loading: boolean;
  savingModel: boolean;
  updatingPermissions: boolean;
  updatingMemory: boolean;
  errorMessage: string | null;
  onRefresh: () => void;
  onSaveModel: (model: string) => Promise<void> | void;
  onToggleR1AutoAllow: (enabled: boolean) => Promise<void> | void;
  onStartTrustedSession: (durationMinutes: number, allowedTools: string[]) => Promise<void> | void;
  onRevokeTrustedSession: () => Promise<void> | void;
  onFilterMemory: (category?: MemoryCategory, query?: string) => Promise<void> | void;
  onCreateMemory: (payload: {
    category: MemoryCategory;
    key: string;
    title: string;
    content: string;
  }) => Promise<void> | void;
  onUpdateMemory: (
    entryId: string,
    payload: { title?: string; content?: string; confirmed?: boolean }
  ) => Promise<void> | void;
  onDeleteMemory: (entryId: string) => Promise<void> | void;
  onClearMemoryCategory: (category: MemoryCategory) => Promise<void> | void;
  onRefreshMemoryProbes: () => Promise<void> | void;
}

export function SettingsView({
  status,
  diagnostics,
  aiStatus,
  permissionsStatus,
  registeredTools,
  memoryData,
  loading,
  savingModel,
  updatingPermissions,
  updatingMemory,
  errorMessage,
  onRefresh,
  onSaveModel,
  onToggleR1AutoAllow,
  onStartTrustedSession,
  onRevokeTrustedSession,
  onFilterMemory,
  onCreateMemory,
  onUpdateMemory,
  onDeleteMemory,
  onClearMemoryCategory,
  onRefreshMemoryProbes,
}: SettingsViewProps) {
  const [modelInput, setModelInput] = useState(aiStatus?.configured_model ?? "qwen2.5:3b");
  const [trustedMinutes, setTrustedMinutes] = useState<number>(15);

  useEffect(() => {
    if (aiStatus?.configured_model) {
      setModelInput(aiStatus.configured_model);
    }
  }, [aiStatus?.configured_model]);

  const handleModelSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = modelInput.trim();
    if (!cleaned) {
      return;
    }
    await onSaveModel(cleaned);
  };

  return (
    <section aria-label="Ustawienia i diagnostyka" className="w-full max-w-2xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-[#191A20] p-4">
        <div>
          <h1 className="text-base font-semibold text-[#F2F2F5]">Settings</h1>
          <p className="text-xs text-[#F2F2F5]/55">
            Rzeczywisty stan backendu, lokalnego AI Engine, bazy danych i środowiska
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

      <div
        data-testid="permissions-settings-card"
        className="rounded-2xl border border-white/10 bg-[#191A20] p-4 text-xs space-y-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[#F2F2F5]/50">
              Permission Manager (R0–R4) i Sesja zaufana
            </h2>
            <p className="mt-1 text-[#F2F2F5]/75">
              R0: odczyt auto · R2: zgoda lub sesja zaufana · R3: zawsze osobna zgoda · R4: zablokowane
            </p>
          </div>
          {permissionsStatus && (
            <button
              type="button"
              disabled={updatingPermissions}
              onClick={() => void onToggleR1AutoAllow(!permissionsStatus.policy.r1_auto_allow)}
              className="rounded-lg border border-white/10 bg-[#101114] px-3 py-1.5 text-xs font-medium text-[#F2F2F5] transition hover:border-[#9275E8]/60 disabled:opacity-50"
            >
              R1 auto: {permissionsStatus.policy.r1_auto_allow ? "Włączone" : "Wymaga zgody"}
            </button>
          )}
        </div>

        <div className="rounded-xl bg-[#101114] p-3">
          {permissionsStatus?.trusted_session ? (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-medium text-[#7FDAB3]">
                  Sesja zaufana aktywna ({Math.ceil(permissionsStatus.trusted_session.remaining_seconds / 60)} min)
                </p>
                <p className="mt-0.5 text-[11px] text-[#F2F2F5]/60">
                  Narzędzia: {permissionsStatus.trusted_session.allowed_tools.join(", ")} · Zakres:{" "}
                  <code>{permissionsStatus.trusted_session.scope_path}</code>
                </p>
              </div>
              <button
                type="button"
                disabled={updatingPermissions}
                onClick={() => void onRevokeTrustedSession()}
                className="rounded-lg border border-[#E05A6D]/45 bg-[#E05A6D]/15 px-3 py-1.5 text-xs font-medium text-[#F4A6B0] hover:bg-[#E05A6D]/25 disabled:opacity-50"
              >
                Zakończ sesję zaufaną
              </button>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-[#F2F2F5]/70">
                  Sesja zaufana dla R2 (notes.save, files.write, terminal.run_allowed):
                </span>
                <select
                  aria-label="Czas sesji zaufanej"
                  value={trustedMinutes}
                  onChange={(e) => setTrustedMinutes(Number(e.target.value))}
                  className="rounded-md border border-white/10 bg-[#191A20] px-2 py-1 text-xs text-[#F2F2F5]"
                >
                  <option value={5}>5 min</option>
                  <option value={15}>15 min</option>
                  <option value={30}>30 min</option>
                </select>
              </div>
              <button
                type="button"
                disabled={updatingPermissions}
                onClick={() =>
                  void onStartTrustedSession(trustedMinutes, [
                    "notes.save",
                    "files.write",
                    "terminal.run_allowed",
                  ])
                }
                className="rounded-lg border border-[#9275E8]/45 bg-[#9275E8]/15 px-3 py-1.5 text-xs font-medium text-[#F2F2F5] hover:bg-[#9275E8]/25 disabled:opacity-50"
              >
                Uruchom sesję zaufaną
              </button>
            </div>
          )}
        </div>

        {permissionsStatus?.allowed_scopes && (
          <div className="rounded-xl bg-[#101114] p-3 text-[11px] text-[#F2F2F5]/70 space-y-1.5">
            <div>
              <span className="font-medium text-[#F2F2F5]/90">Dozwolone katalogi zapisu (R2): </span>
              <code className="break-all text-[#C5B4FA]">
                {permissionsStatus.allowed_scopes.write_roots.join(" · ")}
              </code>
            </div>
            <div>
              <span className="font-medium text-[#F2F2F5]/90">Dozwolone katalogi odczytu (R0): </span>
              <code className="break-all text-[#F2F2F5]/75">
                {permissionsStatus.allowed_scopes.read_roots.join(" · ")}
              </code>
            </div>
          </div>
        )}
      </div>

      <MemorySettingsCard
        memoryData={memoryData}
        busy={updatingMemory}
        onFilter={onFilterMemory}
        onCreate={onCreateMemory}
        onUpdate={onUpdateMemory}
        onDelete={onDeleteMemory}
        onClearCategory={onClearMemoryCategory}
        onRefreshProbes={onRefreshMemoryProbes}
      />

      {registeredTools.length > 0 && (
        <div
          data-testid="tool-registry-card"
          className="rounded-2xl border border-white/10 bg-[#191A20] p-4 text-xs"
        >
          <h2 className="mb-3 text-[11px] font-semibold uppercase tracking-wider text-[#F2F2F5]/50">
            Tool Registry ({registeredTools.length})
          </h2>
          <ul className="space-y-1.5">
            {registeredTools.map((tool) => (
              <li
                key={tool.name}
                className="flex items-center justify-between gap-3 rounded-lg bg-[#101114] px-3 py-2"
              >
                <div className="min-w-0">
                  <span className="font-mono font-medium text-[#F2F2F5]">{tool.name}</span>
                  <span className="ml-2 text-[#F2F2F5]/60">{tool.description}</span>
                </div>
                <span className="shrink-0 rounded-full bg-[#9275E8]/20 px-2 py-0.5 text-[11px] font-semibold text-[#C5B4FA]">
                  {tool.risk_level}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="rounded-2xl border border-white/10 bg-[#191A20] p-4 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[#F2F2F5]/50">
              Lokalne AI Engine ({aiStatus?.provider ?? "ollama"})
            </h2>
            <p className="mt-1 text-[#F2F2F5]/80">
              {aiStatus?.status_message ?? "Sprawdzanie dostępności lokalnego providera..."}
            </p>
          </div>

          <span
            className={`rounded-full px-2.5 py-1 text-[11px] font-medium ${
              aiStatus?.ready
                ? "bg-[#5AC89A]/20 text-[#7FDAB3]"
                : aiStatus?.provider_available
                  ? "bg-[#E5A93C]/20 text-[#F2C97D]"
                  : "bg-white/10 text-[#F2F2F5]/65"
            }`}
          >
            {aiStatus?.ready
              ? "Model gotowy"
              : aiStatus?.provider_available
                ? "Brak modelu"
                : "Ollama niedostępna"}
          </span>
        </div>

        {aiStatus?.routing_warning && (
          <p className="mt-3 rounded-lg border border-[#E5A93C]/30 bg-[#E5A93C]/10 px-3 py-2 text-[#F2C97D]">
            {aiStatus.routing_warning}
          </p>
        )}

        <form onSubmit={(e) => void handleModelSubmit(e)} className="mt-4 flex flex-wrap gap-2">
          <input
            type="text"
            value={modelInput}
            onChange={(e) => setModelInput(e.target.value)}
            aria-label="Aktywny model lokalny"
            placeholder="np. qwen2.5:3b"
            className="min-w-[180px] flex-1 rounded-lg border border-white/10 bg-[#101114] px-3 py-2 text-xs text-[#F2F2F5] focus:border-[#9275E8] focus:outline-none"
          />
          <button
            type="submit"
            disabled={savingModel || !modelInput.trim()}
            className="rounded-lg bg-[#9275E8] px-3.5 py-2 text-xs font-semibold text-[#101114] transition hover:bg-[#A68EF0] disabled:opacity-50"
          >
            {savingModel ? "Zapisywanie..." : "Zapisz model"}
          </button>
        </form>

        {aiStatus && aiStatus.installed_models.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            <span className="text-[#F2F2F5]/50">Zainstalowane w Ollama:</span>
            {aiStatus.installed_models.map((m) => (
              <button
                key={m.name}
                type="button"
                onClick={() => setModelInput(m.name)}
                className="rounded-md border border-[#9275E8]/35 bg-[#9275E8]/10 px-2 py-0.5 text-[11px] text-[#C5B4FA] hover:bg-[#9275E8]/20"
              >
                {m.name}
              </button>
            ))}
          </div>
        )}

        {aiStatus && (
          <div className="mt-4 space-y-2 border-t border-white/10 pt-3">
            <div className="flex flex-wrap justify-between gap-2 text-[11px] text-[#F2F2F5]/55">
              <span>Adres lokalny: {aiStatus.base_url}</span>
              <span>Chmura: {aiStatus.cloud_enabled ? "włączona" : "wyłączona (local-first)"}</span>
            </div>
            <p className="text-[11px] text-[#F2F2F5]/55">
              Rekomendowane lekkie modele dla 4 GB VRAM (GTX 1650 SUPER):
            </p>
            <ul className="grid gap-1.5 sm:grid-cols-3">
              {aiStatus.recommended_models.map((rec) => (
                <li key={rec.name} className="rounded-lg bg-[#101114] p-2.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() => setModelInput(rec.name)}
                    className="font-semibold text-[#C5B4FA] hover:underline"
                  >
                    {rec.name}
                  </button>
                  <span className="block text-[#F2F2F5]/55">{rec.approx_size}</span>
                  <span className="block text-[#F2F2F5]/45">{rec.license}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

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
                <dt className="text-[#F2F2F5]/55">Zadania / Wiadomości</dt>
                <dd className="font-medium text-[#F2F2F5]">
                  {status.database.task_count ?? 0} / {status.database.message_count ?? 0}
                </dd>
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
              AI lokalne: {diagnostics.readiness.local_ai ? "wykryto Ollamę" : "brak Ollamy"}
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
