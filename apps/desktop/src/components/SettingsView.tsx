import { useState, type FormEvent } from "react";
import type {
  AIStatusResponse,
  DesktopSettings,
  DesktopSettingsUpdatePayload,
  DiagnosticsResponse,
  GeminiAIConfigUpdatePayload,
  GeminiAITestResult,
  HoloDeskSettingsUpdatePayload,
  HoloDeskStatusResponse,
  MemoryCategory,
  MemoryListResponse,
  PermissionsStatusResponse,
  PlaybookListResponse,
  PluginCandidateListResponse,
  PluginFactoryGeneratePayload,
  PluginListResponse,
  RegisteredToolInfo,
  StatusResponse,
  VisionStatusResponse,
  VoiceSettingsUpdatePayload,
  VoiceStatusResponse,
} from "../types/system";
import { MemorySettingsCard } from "./MemorySettingsCard";
import { PlaybookSettingsCard } from "./PlaybookSettingsCard";
import { PluginFactoryCard } from "./PluginFactoryCard";
import { PluginSettingsCard } from "./PluginSettingsCard";

const DEFAULT_GEMINI_MODELS = [
  "gemini-3.5-flash-lite",
  "gemini-2.5-flash-lite",
  "gemini-2.0-flash",
  "gemini-2.5-pro",
];

const DIAGNOSTIC_TOOL_LABELS: Record<string, string> = {
  python: "Python",
  git: "Git",
  node: "Node.js",
  npm: "npm",
  gpu: "GPU (NVIDIA)",
  webview2: "WebView2 Runtime",
  voice_microphone: "Głos · Mikrofon",
  voice_stt: "Głos · Rozpoznawanie mowy (STT)",
  voice_tts: "Głos · Synteza mowy (TTS)",
  vision_capture: "Vision · Przechwytywanie ekranu",
  vision_ocr: "Vision · Silnik OCR",
  plugins: "Pluginy / Rozszerzenia",
};

interface SettingsViewProps {
  status: StatusResponse | null;
  diagnostics: DiagnosticsResponse | null;
  aiStatus: AIStatusResponse | null;
  desktopSettings?: DesktopSettings | null;
  holodeskStatus?: HoloDeskStatusResponse | null;
  voiceStatus?: VoiceStatusResponse | null;
  visionStatus?: VisionStatusResponse | null;
  pluginsData?: PluginListResponse | null;
  pluginCandidatesData?: PluginCandidateListResponse | null;
  permissionsStatus: PermissionsStatusResponse | null;
  registeredTools: RegisteredToolInfo[];
  memoryData: MemoryListResponse | null;
  playbooksData?: PlaybookListResponse | null;
  loading: boolean;
  updatingAI?: boolean;
  testingAI?: boolean;
  aiTestResult?: GeminiAITestResult | null;
  updatingDesktopSettings?: boolean;
  updatingHoloDesk?: boolean;
  updatingVoice?: boolean;
  voiceFeedback?: string | null;
  updatingPlugins?: boolean;
  loadingPluginCandidates?: boolean;
  generatingPlugin?: boolean;
  pluginFactoryActionId?: string | null;
  pluginFactoryError?: string | null;
  pluginFactoryFeedback?: string | null;
  updatingPermissions: boolean;
  updatingMemory: boolean;
  loadingPlaybooks?: boolean;
  updatingPlaybooks?: boolean;
  deletingPlaybookId?: string | null;
  playbooksError?: string | null;
  errorMessage: string | null;
  onRefresh: () => void;
  onUpdateAIConfig?: (payload: GeminiAIConfigUpdatePayload) => Promise<boolean | void> | void;
  onTestAIConnection?: () => Promise<void> | void;
  onUpdateDesktopSettings?: (payload: DesktopSettingsUpdatePayload) => Promise<void> | void;
  onUpdateHoloDeskSettings?: (payload: HoloDeskSettingsUpdatePayload) => Promise<void> | void;
  onUpdateVoiceSettings?: (payload: VoiceSettingsUpdatePayload) => Promise<void> | void;
  onTestVoiceSpeak?: () => Promise<void> | void;
  onInterruptVoice?: () => Promise<void> | void;
  onRefreshPlugins?: () => Promise<void> | void;
  onValidatePlugin?: (pluginId: string) => Promise<void> | void;
  onTestPlugin?: (pluginId: string) => Promise<void> | void;
  onAcceptPlugin?: (pluginId: string) => Promise<void> | void;
  onEnablePlugin?: (pluginId: string) => Promise<void> | void;
  onDisablePlugin?: (pluginId: string) => Promise<void> | void;
  onRevokePlugin?: (pluginId: string) => Promise<void> | void;
  onRefreshPluginCandidates?: () => Promise<void> | void;
  onGeneratePluginCandidate?: (
    payload: PluginFactoryGeneratePayload
  ) => Promise<boolean | void> | void;
  onInstallPluginCandidate?: (candidateId: string) => Promise<void> | void;
  onRejectPluginCandidate?: (candidateId: string) => Promise<void> | void;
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
  onRefreshPlaybooks?: () => Promise<void> | void;
  onDeletePlaybook?: (playbookId: string) => Promise<void> | void;
}

export function SettingsView({
  status,
  diagnostics,
  aiStatus,
  desktopSettings = null,
  holodeskStatus = null,
  voiceStatus = null,
  visionStatus = null,
  pluginsData = null,
  pluginCandidatesData = null,
  permissionsStatus,
  registeredTools,
  memoryData,
  playbooksData = null,
  loading,
  updatingAI = false,
  testingAI = false,
  aiTestResult = null,
  updatingDesktopSettings = false,
  updatingHoloDesk = false,
  updatingVoice = false,
  voiceFeedback = null,
  updatingPlugins = false,
  loadingPluginCandidates = false,
  generatingPlugin = false,
  pluginFactoryActionId = null,
  pluginFactoryError = null,
  pluginFactoryFeedback = null,
  updatingPermissions,
  updatingMemory,
  loadingPlaybooks = false,
  updatingPlaybooks = false,
  deletingPlaybookId = null,
  playbooksError = null,
  errorMessage,
  onRefresh,
  onUpdateAIConfig,
  onTestAIConnection,
  onUpdateDesktopSettings,
  onUpdateHoloDeskSettings,
  onUpdateVoiceSettings,
  onTestVoiceSpeak,
  onInterruptVoice,
  onRefreshPlugins,
  onValidatePlugin,
  onTestPlugin,
  onAcceptPlugin,
  onEnablePlugin,
  onDisablePlugin,
  onRevokePlugin,
  onRefreshPluginCandidates,
  onGeneratePluginCandidate,
  onInstallPluginCandidate,
  onRejectPluginCandidate,
  onToggleR1AutoAllow,
  onStartTrustedSession,
  onRevokeTrustedSession,
  onFilterMemory,
  onCreateMemory,
  onUpdateMemory,
  onDeleteMemory,
  onClearMemoryCategory,
  onRefreshMemoryProbes,
  onRefreshPlaybooks,
  onDeletePlaybook,
}: SettingsViewProps) {
  const [trustedMinutes, setTrustedMinutes] = useState<number>(15);
  const [apiKeyInput, setApiKeyInput] = useState("");

  const apiKeyConfigured = Boolean(aiStatus?.api_key_configured ?? false);
  const selectedGeminiModel =
    aiStatus?.selected_model ?? aiStatus?.configured_model ?? DEFAULT_GEMINI_MODELS[0];
  const baseGeminiModels =
    aiStatus && aiStatus.available_models && aiStatus.available_models.length > 0
      ? aiStatus.available_models
      : DEFAULT_GEMINI_MODELS;
  const geminiModels = baseGeminiModels.includes(selectedGeminiModel)
    ? baseGeminiModels
    : [selectedGeminiModel, ...baseGeminiModels];

  const handleSaveApiKey = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = apiKeyInput.trim();
    if (!cleaned || !onUpdateAIConfig) {
      return;
    }
    try {
      const saved = await onUpdateAIConfig({ api_key: cleaned });
      if (saved !== false) {
        setApiKeyInput("");
      }
    } finally {
      // Never retain plaintext secret input longer than needed.
      setApiKeyInput("");
    }
  };

  return (
    <section aria-label="Ustawienia i diagnostyka" className="w-full max-w-2xl space-y-4">
      <div className="aether-tactical-panel aether-chamfer flex flex-wrap items-center justify-between gap-3 border border-white/15 bg-[#13151B] p-4">
        <div>
          <h1 className="font-mono text-sm font-bold uppercase tracking-[0.16em] text-[#F2F2F5]">
            Settings
          </h1>
          <p className="mt-0.5 text-xs text-[#F2F2F5]/55">
            Konfiguracja Gemini API oraz lokalnego bezpieczeństwa R0–R4, bazy danych i środowiska
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="aether-cut-sm border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#D4C7FC] transition hover:bg-[#7B3FE4]/35 disabled:opacity-50"
        >
          {loading ? "Sprawdzanie..." : "Odśwież diagnostykę"}
        </button>
      </div>

      {errorMessage && (
        <p
          role="alert"
          className="rounded-[3px] border border-[#E05A6D]/45 bg-[#E05A6D]/12 px-4 py-3 text-xs text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}

      <div
        data-testid="permissions-settings-card"
        className="aether-tactical-panel aether-chamfer space-y-3 border border-white/15 bg-[#13151B] p-4 text-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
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
              className="aether-cut-sm border border-white/15 bg-[#0A0B0E] px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:border-[#9275E8]/70 disabled:opacity-50"
            >
              R1 auto: {permissionsStatus.policy.r1_auto_allow ? "Włączone" : "Wymaga zgody"}
            </button>
          )}
        </div>

        <div className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3">
          {permissionsStatus?.trusted_session ? (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.1em] tabular-nums text-[#7FDAB3]">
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
                className="aether-cut-sm border border-[#E05A6D]/55 bg-[#E05A6D]/15 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] hover:bg-[#E05A6D]/25 disabled:opacity-50"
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
                  className="rounded-[2px] border border-white/15 bg-[#13151B] px-2 py-1 font-mono text-xs text-[#F2F2F5]"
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
                className="aether-cut-sm border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5] hover:bg-[#7B3FE4]/35 disabled:opacity-50"
              >
                Uruchom sesję zaufaną
              </button>
            </div>
          )}
        </div>

        {permissionsStatus?.allowed_scopes && (
          <div className="space-y-1.5 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-[11px] text-[#F2F2F5]/70">
            <div>
              <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#F2F2F5]/90">
                Dozwolone katalogi zapisu (R2):{" "}
              </span>
              <code className="break-all text-[#C5B4FA]">
                {permissionsStatus.allowed_scopes.write_roots.join(" · ")}
              </code>
            </div>
            <div>
              <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#F2F2F5]/90">
                Dozwolone katalogi odczytu (R0):{" "}
              </span>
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

      {onDeletePlaybook && (
        <PlaybookSettingsCard
          playbooksData={playbooksData}
          loading={loadingPlaybooks}
          busy={updatingPlaybooks}
          deletingId={deletingPlaybookId}
          errorMessage={playbooksError}
          onRefresh={onRefreshPlaybooks}
          onDelete={onDeletePlaybook}
        />
      )}

      {onInstallPluginCandidate && onRejectPluginCandidate && (
        <PluginFactoryCard
          variant="settings"
          candidatesData={pluginCandidatesData}
          loading={loadingPluginCandidates}
          generating={generatingPlugin}
          actionCandidateId={pluginFactoryActionId}
          geminiConfigured={apiKeyConfigured}
          errorMessage={pluginFactoryError}
          feedbackMessage={pluginFactoryFeedback}
          onRefresh={onRefreshPluginCandidates}
          onGenerate={onGeneratePluginCandidate}
          onInstall={onInstallPluginCandidate}
          onReject={onRejectPluginCandidate}
        />
      )}

      {onRefreshPlugins &&
        onValidatePlugin &&
        onTestPlugin &&
        onAcceptPlugin &&
        onEnablePlugin &&
        onDisablePlugin &&
        onRevokePlugin && (
          <PluginSettingsCard
            pluginsData={pluginsData}
            busy={updatingPlugins}
            onRefresh={onRefreshPlugins}
            onValidate={onValidatePlugin}
            onTest={onTestPlugin}
            onAccept={onAcceptPlugin}
            onEnable={onEnablePlugin}
            onDisable={onDisablePlugin}
            onRevoke={onRevokePlugin}
          />
        )}

      {registeredTools.length > 0 && (
        <div
          data-testid="tool-registry-card"
          className="aether-tactical-panel aether-chamfer border border-white/15 bg-[#13151B] p-4 text-xs"
        >
          <h2 className="mb-3 font-mono text-[11px] font-semibold uppercase tracking-[0.14em] tabular-nums text-[#9275E8]">
            Tool Registry ({registeredTools.length})
          </h2>
          <ul className="space-y-1.5">
            {registeredTools.map((tool) => (
              <li
                key={tool.name}
                className="flex items-center justify-between gap-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] px-3 py-2"
              >
                <div className="min-w-0">
                  <span className="font-mono font-medium text-[#F2F2F5]">{tool.name}</span>
                  <span className="ml-2 text-[#F2F2F5]/60">{tool.description}</span>
                </div>
                <span className="shrink-0 rounded-[2px] border border-[#7B3FE4]/50 bg-[#7B3FE4]/20 px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-[#C5B4FA]">
                  {tool.risk_level}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div
        data-testid="gemini-ai-settings-card"
        className="aether-tactical-panel aether-chamfer space-y-4 border border-white/15 bg-[#13151B] p-4 text-xs"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
              Gemini API
            </h2>
            <p className="mt-1 text-[#F2F2F5]/75">
              {aiStatus?.status_message ??
                "Skonfiguruj klucz API Google AI Studio, aby korzystać z rozmowy, planowania i routingu narzędzi."}
            </p>
          </div>

          <span
            data-testid="gemini-status-badge"
            className={`shrink-0 rounded-[2px] border border-white/10 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] ${
              aiStatus?.status === "ready"
                ? "bg-[#5AC89A]/20 text-[#7FDAB3]"
                : aiStatus?.status === "error"
                  ? "bg-[#E05A6D]/20 text-[#F4A6B0]"
                  : "bg-[#E5A93C]/20 text-[#F2C97D]"
            }`}
          >
            {aiStatus?.status === "ready"
              ? "Połączono"
              : aiStatus?.status === "error"
                ? "Błąd połączenia"
                : "Brak klucza API"}
          </span>
        </div>

        <div className="space-y-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label
              htmlFor="gemini-model-select"
              className="font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]"
            >
              Model Google Gemini
            </label>
            <select
              id="gemini-model-select"
              aria-label="Model Google Gemini"
              data-testid="gemini-model-select"
              value={selectedGeminiModel}
              disabled={updatingAI || !onUpdateAIConfig}
              onChange={(e) => void onUpdateAIConfig?.({ model: e.target.value })}
              className="rounded-[2px] border border-white/15 bg-[#13151B] px-2.5 py-1.5 font-mono text-xs text-[#F2F2F5] focus:border-[#9275E8] focus:outline-none disabled:opacity-50"
            >
              {geminiModels.map((modelName) => (
                <option key={modelName} value={modelName}>
                  {modelName}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-2.5 border-t border-white/10 pt-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]">
                Klucz API Google AI Studio
              </span>
              <span
                data-testid="gemini-key-status"
                className={`rounded-[2px] border border-white/10 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] ${
                  apiKeyConfigured
                    ? "bg-[#5AC89A]/20 text-[#7FDAB3]"
                    : "bg-white/10 text-[#F2F2F5]/60"
                }`}
              >
                {apiKeyConfigured
                  ? `Klucz skonfigurowany${aiStatus?.storage_backend ? ` (${aiStatus.storage_backend})` : ""}`
                  : "Brak klucza"}
              </span>
            </div>

            <form
              onSubmit={(e) => void handleSaveApiKey(e)}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                type="password"
                autoComplete="off"
                spellCheck={false}
                value={apiKeyInput}
                onChange={(e) => setApiKeyInput(e.target.value)}
                aria-label="Klucz API Google AI Studio (Gemini)"
                data-testid="gemini-api-key-input"
                placeholder={
                  apiKeyConfigured
                    ? "Wklej nowy klucz, aby nadpisać zapisany..."
                    : "Wklej klucz API Google AI Studio..."
                }
                className="min-w-[200px] flex-1 rounded-[3px] border border-white/15 bg-[#13151B] px-3 py-2 text-xs text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:border-[#9275E8] focus:outline-none"
              />
              <button
                type="submit"
                data-testid="gemini-save-key-btn"
                disabled={updatingAI || !apiKeyInput.trim() || !onUpdateAIConfig}
                className="aether-cut-sm bg-[#7B3FE4] px-3.5 py-2 font-mono text-[10px] font-bold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:bg-[#9275E8] disabled:opacity-50"
              >
                {updatingAI ? "Zapisywanie..." : "Zapisz klucz"}
              </button>
            </form>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="gemini-test-connection-btn"
                disabled={testingAI || updatingAI || !apiKeyConfigured || !onTestAIConnection}
                onClick={() => void onTestAIConnection?.()}
                className="aether-cut-sm border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#D4C7FC] transition hover:bg-[#7B3FE4]/35 disabled:opacity-45"
              >
                {testingAI ? "Testowanie..." : "Testuj połączenie"}
              </button>
              <button
                type="button"
                data-testid="gemini-clear-key-btn"
                disabled={updatingAI || !apiKeyConfigured || !onUpdateAIConfig}
                onClick={() => void onUpdateAIConfig?.({ clear_api_key: true })}
                className="aether-cut-sm border border-[#E05A6D]/50 bg-[#E05A6D]/12 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/25 disabled:opacity-45"
              >
                Usuń klucz
              </button>
              <span className="text-[11px] text-[#F2F2F5]/45">
                Klucz nigdy nie jest zapisywany w przeglądarce, SQLite ani logach.
              </span>
            </div>

            {aiTestResult && (
              <p
                data-testid="gemini-test-result"
                className={`rounded-[3px] border px-3 py-2 text-[11px] ${
                  aiTestResult.ok
                    ? "border-[#5AC89A]/40 bg-[#5AC89A]/10 text-[#BFEFD9]"
                    : "border-[#E05A6D]/45 bg-[#E05A6D]/10 text-[#F4A6B0]"
                }`}
              >
                {aiTestResult.message}
              </p>
            )}
          </div>
        </div>

        <div
          data-testid="gemini-security-notice"
          className="rounded-[3px] border border-[#7B3FE4]/40 border-l-2 border-l-[#9275E8] bg-[#7B3FE4]/10 px-3.5 py-2.5 text-[11px] text-[#D4C7FC]"
        >
          <strong className="font-mono text-[10px] font-semibold uppercase tracking-[0.1em]">
            Lokalne bezpieczeństwo (R0–R4):
          </strong>{" "}
          {aiStatus?.local_execution_notice ??
            "Przed wysłaniem promptu do Gemini API sekrety i tokeny są automatycznie maskowane lokalnie (redact_text). Wykonywanie narzędzi, Permission Manager (R0–R4) i Sandbox Python (-I) działają w 100% lokalnie."}
        </div>
      </div>

      <div
        data-testid="voice-settings-card"
        className="aether-tactical-panel aether-chamfer space-y-4 border border-white/15 bg-[#13151B] p-4 text-xs"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
              System głosowy (Voice Engine)
            </h2>
            <p className="mt-1 text-[#F2F2F5]/75">
              Mikrofon jest <strong>domyślnie wyłączony</strong>, bez ciągłego nasłuchiwania (wake
              word wyłączony). Sesja startuje wyłącznie ręcznie przez Push-to-Talk.
            </p>
          </div>
          <span
            data-testid="voice-status-badge"
            className={`shrink-0 rounded-[2px] border border-white/10 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] ${
              voiceStatus?.session_active
                ? "bg-[#7B3FE4]/25 text-[#D4C7FC]"
                : voiceStatus?.settings.voice_enabled
                  ? "bg-white/10 text-[#F2F2F5]/80"
                  : "bg-white/5 text-[#F2F2F5]/55"
            }`}
          >
            {voiceStatus?.session_active
              ? voiceStatus.speaking
                ? "Sesja aktywna · Mówi"
                : "Sesja aktywna · Nasłuch"
              : "Mikrofon wyłączony"}
          </span>
        </div>

        {voiceStatus && (
          <>
            <div className="grid gap-2 sm:grid-cols-3">
              <div
                data-testid="voice-diag-audio-input"
                className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-2.5 text-[11px]"
              >
                <span className="block font-mono text-[10px] uppercase tracking-[0.08em] text-[#F2F2F5]/45">
                  Audio Input (Mikrofon)
                </span>
                <span
                  className={`mt-0.5 block font-mono text-[11px] font-semibold ${
                    voiceStatus.audio_input_available ? "text-[#7FDAB3]" : "text-[#F2C97D]"
                  }`}
                >
                  {voiceStatus.audio_input_available ? "Dostępny" : "Brak urządzenia"}
                </span>
              </div>
              <div
                data-testid="voice-diag-stt"
                className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-2.5 text-[11px]"
              >
                <span className="block font-mono text-[10px] uppercase tracking-[0.08em] text-[#F2F2F5]/45">
                  STT ({voiceStatus.stt_engine.name})
                </span>
                <span
                  className={`mt-0.5 block font-mono text-[11px] font-semibold ${
                    voiceStatus.stt_engine.available ? "text-[#7FDAB3]" : "text-[#F2C97D]"
                  }`}
                >
                  {voiceStatus.stt_engine.available ? "Gotowy" : "Niedostępny"}
                </span>
                {voiceStatus.stt_engine.reason && (
                  <span className="mt-0.5 block text-[10px] text-[#F2F2F5]/45">
                    {voiceStatus.stt_engine.reason}
                  </span>
                )}
              </div>
              <div
                data-testid="voice-diag-tts"
                className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-2.5 text-[11px]"
              >
                <span className="block font-mono text-[10px] uppercase tracking-[0.08em] text-[#F2F2F5]/45">
                  TTS ({voiceStatus.tts_engine.name})
                </span>
                <span
                  className={`mt-0.5 block font-mono text-[11px] font-semibold ${
                    voiceStatus.tts_engine.available ? "text-[#7FDAB3]" : "text-[#F2C97D]"
                  }`}
                >
                  {voiceStatus.tts_engine.available ? "Gotowy" : "Tryb fallback"}
                </span>
                {voiceStatus.tts_engine.reason && (
                  <span className="mt-0.5 block text-[10px] text-[#F2F2F5]/45">
                    {voiceStatus.tts_engine.reason}
                  </span>
                )}
              </div>
            </div>

            <div className="space-y-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="font-medium text-[#F2F2F5]">Tryb głosowy dostępny</p>
                  <p className="text-[11px] text-[#F2F2F5]/55">
                    Wyłączenie natychmiast kończy aktywną sesję i zwalnia mikrofon.
                  </p>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={voiceStatus.settings.voice_enabled}
                  aria-label="Tryb głosowy dostępny"
                  data-testid="voice-enabled-toggle"
                  disabled={updatingVoice || !onUpdateVoiceSettings}
                  onClick={() =>
                    void onUpdateVoiceSettings?.({
                      voice_enabled: !voiceStatus.settings.voice_enabled,
                    })
                  }
                  className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-[2px] border transition disabled:opacity-50 ${
                    voiceStatus.settings.voice_enabled
                      ? "border-[#9275E8] bg-[#7B3FE4]/40"
                      : "border-white/15 bg-[#13151B]"
                  }`}
                >
                  <span
                    className={`inline-block h-4 w-4 rounded-[1px] transition-transform ${
                      voiceStatus.settings.voice_enabled
                        ? "translate-x-5 bg-[#C5B4FA]"
                        : "translate-x-1 bg-[#F2F2F5]/55"
                    }`}
                  />
                </button>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/10 pt-3">
                <div>
                  <p className="font-medium text-[#F2F2F5]">
                    Conversation Mode (kontynuuj nasłuchiwanie po odpowiedzi)
                  </p>
                  <p className="text-[11px] text-[#F2F2F5]/55">
                    Po odpowiedzi AETHER pozostaje w aktywnej sesji, aż ją ręcznie zakończysz.
                  </p>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={voiceStatus.settings.conversation_mode}
                  aria-label="Conversation Mode"
                  data-testid="voice-conversation-mode-toggle"
                  disabled={updatingVoice || !onUpdateVoiceSettings}
                  onClick={() =>
                    void onUpdateVoiceSettings?.({
                      conversation_mode: !voiceStatus.settings.conversation_mode,
                    })
                  }
                  className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-[2px] border transition disabled:opacity-50 ${
                    voiceStatus.settings.conversation_mode
                      ? "border-[#9275E8] bg-[#7B3FE4]/40"
                      : "border-white/15 bg-[#13151B]"
                  }`}
                >
                  <span
                    className={`inline-block h-4 w-4 rounded-[1px] transition-transform ${
                      voiceStatus.settings.conversation_mode
                        ? "translate-x-5 bg-[#C5B4FA]"
                        : "translate-x-1 bg-[#F2F2F5]/55"
                    }`}
                  />
                </button>
              </div>

              <div className="grid gap-3 border-t border-white/10 pt-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <label htmlFor="voice-default-select" className="block font-medium text-[#F2F2F5]">
                    Wybór głosu domyślnego
                  </label>
                  <select
                    id="voice-default-select"
                    aria-label="Wybór głosu domyślnego"
                    data-testid="voice-default-select"
                    value={voiceStatus.settings.default_voice_id}
                    disabled={updatingVoice || !onUpdateVoiceSettings}
                    onChange={(e) =>
                      void onUpdateVoiceSettings?.({ default_voice_id: e.target.value })
                    }
                    className="w-full rounded-[2px] border border-white/15 bg-[#13151B] px-2.5 py-1.5 text-xs text-[#F2F2F5] focus:border-[#9275E8] focus:outline-none disabled:opacity-50"
                  >
                    {voiceStatus.voices.map((voice) => (
                      <option key={voice.id} value={voice.id}>
                        {voice.name} ({voice.language})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1">
                  <span className="block font-medium text-[#F2F2F5]">Skrót Push-to-Talk</span>
                  <div
                    data-testid="voice-shortcut-display"
                    className="rounded-[2px] border border-white/15 bg-[#13151B] px-3 py-1.5 font-mono text-[11px] text-[#C5B4FA]"
                  >
                    {voiceStatus.settings.push_to_talk_shortcut}
                  </div>
                </div>
              </div>

              <div className="grid gap-3 border-t border-white/10 pt-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <div className="flex items-center justify-between">
                    <label htmlFor="voice-rate-slider" className="font-medium text-[#F2F2F5]">
                      Szybkość mówienia
                    </label>
                    <span
                      data-testid="voice-rate-value"
                      className="font-mono tabular-nums text-[#C5B4FA]"
                    >
                      {voiceStatus.settings.speech_rate.toFixed(1)}x
                    </span>
                  </div>
                  <input
                    id="voice-rate-slider"
                    type="range"
                    aria-label="Szybkość mówienia"
                    data-testid="voice-rate-slider"
                    min={0.5}
                    max={2.0}
                    step={0.1}
                    value={voiceStatus.settings.speech_rate}
                    disabled={updatingVoice || !onUpdateVoiceSettings}
                    onChange={(e) =>
                      void onUpdateVoiceSettings?.({ speech_rate: Number(e.target.value) })
                    }
                    className="w-full accent-[#7B3FE4]"
                  />
                </div>

                <div className="space-y-1">
                  <div className="flex items-center justify-between">
                    <label htmlFor="voice-volume-slider" className="font-medium text-[#F2F2F5]">
                      Głośność
                    </label>
                    <span
                      data-testid="voice-volume-value"
                      className="font-mono tabular-nums text-[#C5B4FA]"
                    >
                      {Math.round(voiceStatus.settings.volume * 100)}%
                    </span>
                  </div>
                  <input
                    id="voice-volume-slider"
                    type="range"
                    aria-label="Głośność głosu"
                    data-testid="voice-volume-slider"
                    min={0}
                    max={100}
                    step={5}
                    value={Math.round(voiceStatus.settings.volume * 100)}
                    disabled={updatingVoice || !onUpdateVoiceSettings}
                    onChange={(e) =>
                      void onUpdateVoiceSettings?.({
                        volume: Number(e.target.value) / 100,
                      })
                    }
                    className="w-full accent-[#7B3FE4]"
                  />
                </div>
              </div>

              <div className="space-y-3 border-t border-white/10 pt-3">
                <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#C5B4FA]">
                  Lokalne wybudzanie (CPU · 0 MB VRAM · brak wysyłki audio przed wybudzeniem)
                </p>

                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-medium text-[#F2F2F5]">
                      Lokalny Wake Word (openWakeWord)
                    </p>
                    <p className="text-[11px] text-[#F2F2F5]/55">
                      Domyślnie wyłączony. Przetwarzanie wyłącznie w RAM na CPU.
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={Boolean(voiceStatus.settings.wake_word_enabled)}
                    aria-label="Lokalny Wake Word"
                    data-testid="voice-wake-word-toggle"
                    disabled={updatingVoice || !onUpdateVoiceSettings}
                    onClick={() =>
                      void onUpdateVoiceSettings?.({
                        wake_word_enabled: !voiceStatus.settings.wake_word_enabled,
                      })
                    }
                    className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-[2px] border transition disabled:opacity-50 ${
                      voiceStatus.settings.wake_word_enabled
                        ? "border-[#9275E8] bg-[#7B3FE4]/40"
                        : "border-white/15 bg-[#13151B]"
                    }`}
                  >
                    <span
                      className={`inline-block h-4 w-4 rounded-[1px] transition-transform ${
                        voiceStatus.settings.wake_word_enabled
                          ? "translate-x-5 bg-[#C5B4FA]"
                          : "translate-x-1 bg-[#F2F2F5]/55"
                      }`}
                    />
                  </button>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-medium text-[#F2F2F5]">
                      Podwójne klaśnięcie (Double Clap Detector)
                    </p>
                    <p className="text-[11px] text-[#F2F2F5]/55">
                      Deterministyczny detektor 2 krótkich impulsów (150–600 ms) na CPU.
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={Boolean(voiceStatus.settings.double_clap_enabled)}
                    aria-label="Podwójne klaśnięcie"
                    data-testid="voice-double-clap-toggle"
                    disabled={updatingVoice || !onUpdateVoiceSettings}
                    onClick={() =>
                      void onUpdateVoiceSettings?.({
                        double_clap_enabled: !voiceStatus.settings.double_clap_enabled,
                      })
                    }
                    className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-[2px] border transition disabled:opacity-50 ${
                      voiceStatus.settings.double_clap_enabled
                        ? "border-[#9275E8] bg-[#7B3FE4]/40"
                        : "border-white/15 bg-[#13151B]"
                    }`}
                  >
                    <span
                      className={`inline-block h-4 w-4 rounded-[1px] transition-transform ${
                        voiceStatus.settings.double_clap_enabled
                          ? "translate-x-5 bg-[#C5B4FA]"
                          : "translate-x-1 bg-[#F2F2F5]/55"
                      }`}
                    />
                  </button>
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <div className="flex items-center justify-between">
                      <label htmlFor="voice-wake-sens" className="font-medium text-[#F2F2F5]">
                        Czułość Wake Word
                      </label>
                      <span className="font-mono tabular-nums text-[#C5B4FA]">
                        {Math.round((voiceStatus.settings.wake_word_sensitivity ?? 0.55) * 100)}%
                      </span>
                    </div>
                    <input
                      id="voice-wake-sens"
                      type="range"
                      data-testid="voice-wake-sensitivity-slider"
                      min={10}
                      max={100}
                      step={5}
                      value={Math.round((voiceStatus.settings.wake_word_sensitivity ?? 0.55) * 100)}
                      disabled={updatingVoice || !onUpdateVoiceSettings}
                      onChange={(e) =>
                        void onUpdateVoiceSettings?.({
                          wake_word_sensitivity: Number(e.target.value) / 100,
                        })
                      }
                      className="w-full accent-[#7B3FE4]"
                    />
                  </div>

                  <div className="space-y-1">
                    <div className="flex items-center justify-between">
                      <label htmlFor="voice-clap-sens" className="font-medium text-[#F2F2F5]">
                        Czułość Double Clap
                      </label>
                      <span className="font-mono tabular-nums text-[#C5B4FA]">
                        {Math.round((voiceStatus.settings.clap_sensitivity ?? 0.6) * 100)}%
                      </span>
                    </div>
                    <input
                      id="voice-clap-sens"
                      type="range"
                      data-testid="voice-clap-sensitivity-slider"
                      min={10}
                      max={100}
                      step={5}
                      value={Math.round((voiceStatus.settings.clap_sensitivity ?? 0.6) * 100)}
                      disabled={updatingVoice || !onUpdateVoiceSettings}
                      onChange={(e) =>
                        void onUpdateVoiceSettings?.({
                          clap_sensitivity: Number(e.target.value) / 100,
                        })
                      }
                      className="w-full accent-[#7B3FE4]"
                    />
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 border-t border-white/10 pt-3">
                <button
                  type="button"
                  data-testid="voice-test-speak-btn"
                  disabled={updatingVoice || !onTestVoiceSpeak}
                  onClick={() => void onTestVoiceSpeak?.()}
                  className="aether-cut-sm border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#D4C7FC] transition hover:bg-[#7B3FE4]/35 disabled:opacity-50"
                >
                  Testuj głos
                </button>
                <button
                  type="button"
                  data-testid="voice-settings-interrupt-btn"
                  disabled={updatingVoice || !onInterruptVoice}
                  onClick={() => void onInterruptVoice?.()}
                  className="aether-cut-sm border border-white/15 bg-[#13151B] px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/80 transition hover:border-[#E5A93C]/60 hover:text-[#F2C97D] disabled:opacity-50"
                >
                  Przerwij
                </button>
              </div>

              {voiceFeedback && (
                <p
                  data-testid="voice-feedback-banner"
                  className="rounded-[3px] border border-[#7B3FE4]/45 bg-[#7B3FE4]/15 px-3 py-1.5 text-[11px] text-[#D4C7FC]"
                >
                  {voiceFeedback}
                </p>
              )}
            </div>
          </>
        )}
      </div>

      <div
        data-testid="desktop-native-settings-card"
        className="aether-tactical-panel aether-chamfer space-y-3 border border-white/15 bg-[#13151B] p-4 text-xs"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
              Tryb natywny Windows 11 · Floating Orb · Schowek
            </h2>
            <p className="mt-1 text-[#F2F2F5]/75">
              Działanie w zasobniku systemowym (System Tray), globalny Kill-Switch{" "}
              <code>Ctrl+Alt+F9</code> oraz opcjonalne akcje schowka.
            </p>
          </div>
          <span className="shrink-0 rounded-[2px] border border-[#7B3FE4]/45 bg-[#7B3FE4]/15 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#C5B4FA]">
            Tauri 2 · Tray
          </span>
        </div>

        <div className="space-y-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="font-medium text-[#F2F2F5]">Autostart z Windows 11</p>
              <p className="text-[11px] text-[#F2F2F5]/55">
                Uruchamia AETHER automatycznie w tle w zasobniku systemowym po zalogowaniu.
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={Boolean(desktopSettings?.autostart_enabled)}
              aria-label="Autostart z Windows 11"
              data-testid="desktop-autostart-toggle"
              disabled={updatingDesktopSettings || !onUpdateDesktopSettings}
              onClick={() =>
                void onUpdateDesktopSettings?.({
                  autostart_enabled: !desktopSettings?.autostart_enabled,
                })
              }
              className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-[2px] border transition disabled:opacity-50 ${
                desktopSettings?.autostart_enabled
                  ? "border-[#9275E8] bg-[#7B3FE4]/40"
                  : "border-white/15 bg-[#13151B]"
              }`}
            >
              <span
                className={`inline-block h-4 w-4 rounded-[1px] transition-transform ${
                  desktopSettings?.autostart_enabled
                    ? "translate-x-5 bg-[#C5B4FA]"
                    : "translate-x-1 bg-[#F2F2F5]/55"
                }`}
              />
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/10 pt-3">
            <div>
              <p className="font-medium text-[#F2F2F5]">Clipboard Quick Actions</p>
              <p className="text-[11px] text-[#F2F2F5]/55">
                Po skopiowaniu tekstu pokazuje pasek Popraw / Skróć / Przetłumacz / Wyjaśnij. Brak
                wysyłki do Gemini przed kliknięciem.
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={Boolean(desktopSettings?.clipboard_quick_actions_enabled)}
              aria-label="Clipboard Quick Actions"
              data-testid="clipboard-quick-actions-toggle"
              disabled={updatingDesktopSettings || !onUpdateDesktopSettings}
              onClick={() =>
                void onUpdateDesktopSettings?.({
                  clipboard_quick_actions_enabled:
                    !desktopSettings?.clipboard_quick_actions_enabled,
                })
              }
              className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-[2px] border transition disabled:opacity-50 ${
                desktopSettings?.clipboard_quick_actions_enabled
                  ? "border-[#9275E8] bg-[#7B3FE4]/40"
                  : "border-white/15 bg-[#13151B]"
              }`}
            >
              <span
                className={`inline-block h-4 w-4 rounded-[1px] transition-transform ${
                  desktopSettings?.clipboard_quick_actions_enabled
                    ? "translate-x-5 bg-[#C5B4FA]"
                    : "translate-x-1 bg-[#F2F2F5]/55"
                }`}
              />
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/10 pt-3">
            <div>
              <p className="font-medium text-[#F2F2F5]">Floating Orb zawsze na wierzchu</p>
              <p className="text-[11px] text-[#F2F2F5]/55">
                Utrzymuje przezroczystą „kroplę szkła” nad oknami innych aplikacji.
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={desktopSettings?.floating_orb_always_on_top ?? true}
              aria-label="Floating Orb zawsze na wierzchu"
              data-testid="floating-always-on-top-toggle"
              disabled={updatingDesktopSettings || !onUpdateDesktopSettings}
              onClick={() =>
                void onUpdateDesktopSettings?.({
                  floating_orb_always_on_top: !(desktopSettings?.floating_orb_always_on_top ?? true),
                })
              }
              className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-[2px] border transition disabled:opacity-50 ${
                (desktopSettings?.floating_orb_always_on_top ?? true)
                  ? "border-[#9275E8] bg-[#7B3FE4]/40"
                  : "border-white/15 bg-[#13151B]"
              }`}
            >
              <span
                className={`inline-block h-4 w-4 rounded-[1px] transition-transform ${
                  (desktopSettings?.floating_orb_always_on_top ?? true)
                    ? "translate-x-5 bg-[#C5B4FA]"
                    : "translate-x-1 bg-[#F2F2F5]/55"
                }`}
              />
            </button>
          </div>
        </div>
      </div>

      <div
        data-testid="holodesk-settings-card"
        className="aether-tactical-panel aether-chamfer space-y-3 border border-white/15 bg-[#13151B] p-4 text-xs"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
              HoloDesk · Kamera i Gesty Dłoni (MediaPipe + OpenCV)
            </h2>
            <p className="mt-1 text-[#F2F2F5]/75">
              100% lokalnie na CPU (0 MB VRAM, brak wysyłki wideo). Gest <code>thumbs_up</code>{" "}
              zatwierdza wyłącznie R2 — R3 zawsze wymaga kliknięcia.
            </p>
          </div>
          <span
            data-testid="holodesk-status-badge"
            className={`shrink-0 rounded-[2px] border border-white/10 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] ${
              holodeskStatus?.running
                ? "bg-[#5AC89A]/20 text-[#7FDAB3]"
                : "bg-white/5 text-[#F2F2F5]/60"
            }`}
          >
            {holodeskStatus?.running ? "Aktywny · CPU" : "Wyłączony"}
          </span>
        </div>

        <div className="space-y-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="font-medium text-[#F2F2F5]">Włącz HoloDesk (gesty dłoni)</p>
              <p className="text-[11px] text-[#F2F2F5]/55">
                {holodeskStatus?.availability_reason ??
                  "open_palm (stop), pinch (Orb), swipe (HUD), thumbs_up/down (R2)."}
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={Boolean(holodeskStatus?.enabled)}
              aria-label="Włącz HoloDesk"
              data-testid="holodesk-enabled-toggle"
              disabled={updatingHoloDesk || !onUpdateHoloDeskSettings}
              onClick={() =>
                void onUpdateHoloDeskSettings?.({
                  enabled: !holodeskStatus?.enabled,
                })
              }
              className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-[2px] border transition disabled:opacity-50 ${
                holodeskStatus?.enabled
                  ? "border-[#9275E8] bg-[#7B3FE4]/40"
                  : "border-white/15 bg-[#13151B]"
              }`}
            >
              <span
                className={`inline-block h-4 w-4 rounded-[1px] transition-transform ${
                  holodeskStatus?.enabled
                    ? "translate-x-5 bg-[#C5B4FA]"
                    : "translate-x-1 bg-[#F2F2F5]/55"
                }`}
              />
            </button>
          </div>

          <div className="grid gap-3 border-t border-white/10 pt-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label htmlFor="holodesk-camera-select" className="block font-medium text-[#F2F2F5]">
                Źródło kamery (USB / Telefon)
              </label>
              <select
                id="holodesk-camera-select"
                data-testid="holodesk-camera-select"
                value={holodeskStatus?.settings.camera_index ?? 0}
                disabled={updatingHoloDesk || !onUpdateHoloDeskSettings}
                onChange={(e) =>
                  void onUpdateHoloDeskSettings?.({ camera_index: Number(e.target.value) })
                }
                className="w-full rounded-[2px] border border-white/15 bg-[#13151B] px-2.5 py-1.5 text-xs text-[#F2F2F5]"
              >
                {(holodeskStatus?.cameras ?? [
                  { index: 0, name: "Kamera domyślna (0)", available: false },
                  { index: 1, name: "Kamera USB / Telefon (1)", available: false },
                  { index: 2, name: "Kamera dodatkowa (2)", available: false },
                ]).map((cam) => (
                  <option key={cam.index} value={cam.index}>
                    {cam.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1">
              <div className="flex items-center justify-between">
                <label htmlFor="holodesk-sens" className="font-medium text-[#F2F2F5]">
                  Czułość gestów
                </label>
                <span className="font-mono tabular-nums text-[#C5B4FA]">
                  {Math.round((holodeskStatus?.settings.sensitivity ?? 0.65) * 100)}%
                </span>
              </div>
              <input
                id="holodesk-sens"
                type="range"
                data-testid="holodesk-sensitivity-slider"
                min={10}
                max={100}
                step={5}
                value={Math.round((holodeskStatus?.settings.sensitivity ?? 0.65) * 100)}
                disabled={updatingHoloDesk || !onUpdateHoloDeskSettings}
                onChange={(e) =>
                  void onUpdateHoloDeskSettings?.({
                    sensitivity: Number(e.target.value) / 100,
                  })
                }
                className="w-full accent-[#7B3FE4]"
              />
            </div>
          </div>
        </div>
      </div>

      <div
        data-testid="vision-settings-card"
        className="aether-tactical-panel aether-chamfer space-y-3 border border-white/15 bg-[#13151B] p-4 text-xs"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
              Vision (Analiza ekranu na żądanie)
            </h2>
            <p className="mt-1 text-[#F2F2F5]/75">
              Analiza ekranu i OCR uruchamiane są wyłącznie na jawne żądanie użytkownika — nigdy w
              tle i nigdy nie wysyłają zrzutów do chmury domyślnie.
            </p>
          </div>
          <span className="shrink-0 rounded-[2px] border border-[#7B3FE4]/45 bg-[#7B3FE4]/15 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#C5B4FA]">
            Na żądanie
          </span>
        </div>

        {visionStatus && (
          <>
            <div className="grid gap-2 sm:grid-cols-2">
              <div
                data-testid="vision-diag-capture"
                className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-2.5 text-[11px]"
              >
                <span className="block font-mono text-[10px] uppercase tracking-[0.08em] text-[#F2F2F5]/45">
                  Przechwytywanie ekranu ({visionStatus.capture_engine})
                </span>
                <span
                  className={`mt-0.5 block font-mono text-[11px] font-semibold ${
                    visionStatus.capture_available ? "text-[#7FDAB3]" : "text-[#F2C97D]"
                  }`}
                >
                  {visionStatus.capture_available ? "Gotowy" : "Niedostępny"}
                </span>
                {visionStatus.capture_reason && (
                  <span className="mt-0.5 block text-[10px] text-[#F2F2F5]/45">
                    {visionStatus.capture_reason}
                  </span>
                )}
              </div>

              <div
                data-testid="vision-diag-ocr"
                className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-2.5 text-[11px]"
              >
                <span className="block font-mono text-[10px] uppercase tracking-[0.08em] text-[#F2F2F5]/45">
                  Silnik OCR ({visionStatus.ocr_engine})
                </span>
                <span
                  className={`mt-0.5 block font-mono text-[11px] font-semibold ${
                    visionStatus.ocr_available ? "text-[#7FDAB3]" : "text-[#F2C97D]"
                  }`}
                >
                  {visionStatus.ocr_available ? "Gotowy" : "Niedostępny"}
                </span>
                {visionStatus.ocr_reason && (
                  <span className="mt-0.5 block text-[10px] text-[#F2F2F5]/45">
                    {visionStatus.ocr_reason}
                  </span>
                )}
              </div>
            </div>

            <dl
              data-testid="vision-privacy-guarantees"
              className="space-y-1.5 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-[11px]"
            >
              <div className="flex flex-wrap justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Nagrywanie w tle</dt>
                <dd className="font-mono font-semibold text-[#7FDAB3]">
                  {visionStatus.background_recording ? "Aktywne" : "Wyłączone (na stałe)"}
                </dd>
              </div>
              <div className="flex flex-wrap justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Domyślna wysyłka zrzutów do chmury</dt>
                <dd className="font-mono font-semibold text-[#7FDAB3]">
                  {visionStatus.cloud_upload_default ? "Włączona" : "Wyłączona"}
                </dd>
              </div>
              <div className="flex flex-wrap justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Zapisywanie zrzutów</dt>
                <dd className="font-mono font-semibold text-[#7FDAB3]">Wyłączone domyślnie</dd>
              </div>
            </dl>
          </>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="aether-tactical-panel aether-chamfer-sm border border-white/15 bg-[#13151B] p-4 text-xs">
          <h2 className="mb-3 font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
            Backend AETHER
          </h2>
          {status ? (
            <dl className="space-y-2 font-mono text-[11px] tabular-nums">
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Wersja</dt>
                <dd className="font-semibold text-[#F2F2F5]">{status.version}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Adres</dt>
                <dd className="font-semibold text-[#F2F2F5]">
                  {status.host}:{status.port}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Czas pracy</dt>
                <dd className="font-semibold text-[#F2F2F5]">{status.uptime_seconds} s</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Sesja</dt>
                <dd className="truncate text-[#C5B4FA]">{status.session_id}</dd>
              </div>
            </dl>
          ) : (
            <p className="text-[#F2F2F5]/55">Brak połączenia z backendem.</p>
          )}
        </div>

        <div className="aether-tactical-panel aether-chamfer-sm border border-white/15 bg-[#13151B] p-4 text-xs">
          <h2 className="mb-3 font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
            Lokalna baza SQLite
          </h2>
          {status ? (
            <dl className="space-y-2 font-mono text-[11px] tabular-nums">
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">SQLite / Schemat</dt>
                <dd className="font-semibold text-[#F2F2F5]">
                  {status.database.sqlite_version} (v{status.database.schema_version ?? 1})
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Zadania / Wiadomości</dt>
                <dd className="font-semibold text-[#F2F2F5]">
                  {status.database.task_count ?? 0} / {status.database.message_count ?? 0}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-[#F2F2F5]/55">Zdarzenia / Sesje</dt>
                <dd className="font-semibold text-[#F2F2F5]">
                  {status.database.event_count} / {status.database.session_count}
                </dd>
              </div>
              <div>
                <dt className="text-[#F2F2F5]/55">Ścieżka pliku</dt>
                <dd className="mt-1 break-all text-[#F2F2F5]/80">{status.database.db_path}</dd>
              </div>
            </dl>
          ) : (
            <p className="text-[#F2F2F5]/55">Brak danych bazy.</p>
          )}
        </div>
      </div>

      {diagnostics && (
        <div
          data-testid="diagnostics-card"
          className="aether-tactical-panel aether-chamfer border border-white/15 bg-[#13151B] p-4 text-xs"
        >
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
              Środowisko i narzędzia ({diagnostics.platform.system} {diagnostics.platform.machine})
            </h2>
            <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] uppercase tracking-[0.1em] tabular-nums text-[#F2F2F5]/55">
              <span>
                AI lokalne: {diagnostics.readiness.local_ai ? "wykryto Ollamę" : "brak Ollamy"}
              </span>
              {diagnostics.plugins && (
                <span data-testid="diagnostics-plugins-summary">
                  · Pluginy: {diagnostics.plugins.enabled}/{diagnostics.plugins.discovered} aktywnych
                </span>
              )}
            </div>
          </div>
          <ul className="space-y-1.5">
            {diagnostics.tools.map((tool) => {
              const displayName = DIAGNOSTIC_TOOL_LABELS[tool.name] ?? tool.name;
              const summaryText =
                tool.version && tool.details
                  ? `${tool.version} — ${tool.details}`
                  : tool.version ?? tool.details ?? "Brak informacji";
              return (
                <li
                  key={tool.name}
                  data-testid={`diag-tool-${tool.name}`}
                  className="flex items-center justify-between gap-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] px-3 py-2"
                >
                  <div className="min-w-0">
                    <span className="font-medium text-[#F2F2F5]">{displayName}</span>
                    <span className="ml-2 text-[#F2F2F5]/60">{summaryText}</span>
                  </div>
                  <span
                    className={`shrink-0 rounded-[2px] border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] ${
                      tool.available
                        ? "border-[#7B3FE4]/50 bg-[#7B3FE4]/20 text-[#C5B4FA]"
                        : "border-white/10 bg-white/5 text-[#F2F2F5]/50"
                    }`}
                  >
                    {tool.available ? "Dostępne" : "Brak"}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </section>
  );
}
