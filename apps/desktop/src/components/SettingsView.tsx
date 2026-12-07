import { useEffect, useState, type FormEvent } from "react";
import type {
  AIProviderId,
  AIStatusResponse,
  CloudAIConfigUpdatePayload,
  CloudAITestResult,
  DiagnosticsResponse,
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
  "gemini-2.5-flash",
  "gemini-2.5-flash-lite",
  "gemini-2.5-pro",
];

const DIAGNOSTIC_TOOL_LABELS: Record<string, string> = {
  python: "Python",
  git: "Git",
  node: "Node.js",
  npm: "npm",
  gpu: "GPU (NVIDIA)",
  ollama: "Ollama (lokalne AI)",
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
  voiceStatus?: VoiceStatusResponse | null;
  visionStatus?: VisionStatusResponse | null;
  pluginsData?: PluginListResponse | null;
  pluginCandidatesData?: PluginCandidateListResponse | null;
  permissionsStatus: PermissionsStatusResponse | null;
  registeredTools: RegisteredToolInfo[];
  memoryData: MemoryListResponse | null;
  playbooksData?: PlaybookListResponse | null;
  loading: boolean;
  savingModel: boolean;
  updatingCloud?: boolean;
  testingCloud?: boolean;
  cloudTestResult?: CloudAITestResult | null;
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
  onSaveModel: (model: string) => Promise<void> | void;
  onUpdateCloudConfig?: (payload: CloudAIConfigUpdatePayload) => Promise<boolean | void> | void;
  onTestCloudConnection?: () => Promise<void> | void;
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
  voiceStatus = null,
  visionStatus = null,
  pluginsData = null,
  pluginCandidatesData = null,
  permissionsStatus,
  registeredTools,
  memoryData,
  playbooksData = null,
  loading,
  savingModel,
  updatingCloud = false,
  testingCloud = false,
  cloudTestResult = null,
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
  onSaveModel,
  onUpdateCloudConfig,
  onTestCloudConnection,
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
  const [modelInput, setModelInput] = useState(aiStatus?.configured_model ?? "qwen2.5:3b");
  const [trustedMinutes, setTrustedMinutes] = useState<number>(15);
  const [apiKeyInput, setApiKeyInput] = useState("");

  useEffect(() => {
    if (aiStatus?.configured_model) {
      setModelInput(aiStatus.configured_model);
    }
  }, [aiStatus?.configured_model]);

  const cloudState = aiStatus?.cloud ?? null;
  const cloudEnabled = Boolean(cloudState?.enabled ?? aiStatus?.cloud_enabled ?? false);
  const apiKeyConfigured = Boolean(cloudState?.api_key_configured ?? false);
  const activeProvider: AIProviderId =
    aiStatus?.active_provider ?? (aiStatus?.cloud_active ? "gemini" : "ollama");
  const selectedGeminiModel = cloudState?.selected_model ?? DEFAULT_GEMINI_MODELS[0];
  const baseGeminiModels =
    cloudState && cloudState.available_models.length > 0
      ? cloudState.available_models
      : DEFAULT_GEMINI_MODELS;
  const geminiModels = baseGeminiModels.includes(selectedGeminiModel)
    ? baseGeminiModels
    : [selectedGeminiModel, ...baseGeminiModels];
  const canActivateGemini = cloudEnabled && apiKeyConfigured;

  const handleSaveCloudApiKey = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = apiKeyInput.trim();
    if (!cleaned || !onUpdateCloudConfig) {
      return;
    }
    try {
      const saved = await onUpdateCloudConfig({ api_key: cleaned });
      if (saved !== false) {
        setApiKeyInput("");
      }
    } finally {
      // Never retain plaintext secret input longer than needed.
      setApiKeyInput("");
    }
  };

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
      <div className="aether-tactical-panel aether-chamfer flex flex-wrap items-center justify-between gap-3 border border-white/15 bg-[#13151B] p-4">
        <div>
          <h1 className="font-mono text-sm font-bold uppercase tracking-[0.16em] text-[#F2F2F5]">
            Settings
          </h1>
          <p className="mt-0.5 text-xs text-[#F2F2F5]/55">
            Rzeczywisty stan backendu, lokalnego AI Engine, bazy danych i środowiska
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
          heavyBrainAvailable={apiKeyConfigured}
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

      <div className="aether-tactical-panel aether-chamfer border border-white/15 bg-[#13151B] p-4 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
              Lokalne AI Engine ({aiStatus?.provider ?? "ollama"})
            </h2>
            <p className="mt-1 text-[#F2F2F5]/80">
              {aiStatus?.status_message ?? "Sprawdzanie dostępności lokalnego providera..."}
            </p>
          </div>

          <span
            className={`rounded-[2px] border border-white/10 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] ${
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
          <p className="mt-3 rounded-[3px] border border-[#E5A93C]/40 bg-[#E5A93C]/10 px-3 py-2 text-[#F2C97D]">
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
            className="min-w-[180px] flex-1 rounded-[3px] border border-white/15 bg-[#0A0B0E] px-3 py-2 font-mono text-xs text-[#F2F2F5] focus:border-[#9275E8] focus:outline-none"
          />
          <button
            type="submit"
            disabled={savingModel || !modelInput.trim()}
            className="aether-cut-sm bg-[#7B3FE4] px-3.5 py-2 font-mono text-[10px] font-bold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:bg-[#9275E8] disabled:opacity-50"
          >
            {savingModel ? "Zapisywanie..." : "Zapisz model"}
          </button>
        </form>

        {aiStatus && aiStatus.installed_models.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/50">
              Zainstalowane w Ollama:
            </span>
            {aiStatus.installed_models.map((m) => (
              <button
                key={m.name}
                type="button"
                onClick={() => setModelInput(m.name)}
                className="rounded-[2px] border border-[#7B3FE4]/45 bg-[#7B3FE4]/15 px-2 py-0.5 font-mono text-[11px] text-[#C5B4FA] hover:bg-[#7B3FE4]/30"
              >
                {m.name}
              </button>
            ))}
          </div>
        )}

        {aiStatus && (
          <div className="mt-4 space-y-2 border-t border-white/10 pt-3">
            <div className="flex flex-wrap justify-between gap-2 font-mono text-[10px] uppercase tracking-[0.08em] text-[#F2F2F5]/55">
              <span>Adres lokalny: {aiStatus.base_url}</span>
              <span>Chmura: {aiStatus.cloud_enabled ? "włączona" : "wyłączona (local-first)"}</span>
            </div>
            <p className="text-[11px] text-[#F2F2F5]/55">
              Rekomendowane lekkie modele dla 4 GB VRAM (GTX 1650 SUPER):
            </p>
            <ul className="grid gap-1.5 sm:grid-cols-3">
              {aiStatus.recommended_models.map((rec) => (
                <li
                  key={rec.name}
                  className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-2.5 text-[11px]"
                >
                  <button
                    type="button"
                    onClick={() => setModelInput(rec.name)}
                    className="font-mono font-semibold text-[#C5B4FA] hover:underline"
                  >
                    {rec.name}
                  </button>
                  <span className="block font-mono text-[10px] text-[#F2F2F5]/55">
                    {rec.approx_size}
                  </span>
                  <span className="block text-[#F2F2F5]/45">{rec.license}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div
        data-testid="cloud-ai-settings-card"
        className="aether-tactical-panel aether-chamfer space-y-4 border border-white/15 bg-[#13151B] p-4 text-xs"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
              Opcjonalny provider chmurowy (Google AI Studio / Gemini)
            </h2>
            <p className="mt-1 text-[#F2F2F5]/75">
              Domyślnie AETHER działa w trybie <strong>local-first (Ollama)</strong>. Chmura jest
              opcjonalna, wyłączona domyślnie i nie jest wymagana do pracy aplikacji.
            </p>
          </div>

          <span
            data-testid="cloud-status-badge"
            className={`shrink-0 rounded-[2px] border border-white/10 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] ${
              activeProvider === "gemini" && cloudState?.status === "ready"
                ? "border-[#E5A93C]/50 bg-[#E5A93C]/15 text-[#F2C97D]"
                : cloudState?.status === "ready"
                  ? "bg-[#5AC89A]/20 text-[#7FDAB3]"
                  : cloudState?.status === "error"
                    ? "bg-[#E05A6D]/20 text-[#F4A6B0]"
                    : cloudEnabled
                      ? "bg-[#E5A93C]/20 text-[#F2C97D]"
                      : "bg-white/10 text-[#F2F2F5]/65"
            }`}
          >
            {!cloudEnabled
              ? "Wyłączony"
              : cloudState?.status === "ready"
                ? activeProvider === "gemini"
                  ? "Aktywny (Chmura)"
                  : "Gotowy"
                : cloudState?.status === "error"
                  ? "Błąd konfiguracji"
                  : "Brak klucza API"}
          </span>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3">
          <div>
            <p className="font-medium text-[#F2F2F5]">Włącz integrację Google Gemini</p>
            <p className="mt-0.5 text-[11px] text-[#F2F2F5]/55">
              Pozwala ręcznie przełączyć rozmowę i routing na Google AI Studio API.
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={cloudEnabled}
            aria-label="Włącz opcjonalnego providera Google Gemini"
            data-testid="cloud-gemini-toggle"
            disabled={updatingCloud || !onUpdateCloudConfig}
            onClick={() =>
              void onUpdateCloudConfig?.({
                enabled: !cloudEnabled,
                ...(!cloudEnabled ? {} : { active_provider: "ollama" }),
              })
            }
            className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-[2px] border transition disabled:opacity-50 ${
              cloudEnabled
                ? "border-[#9275E8] bg-[#7B3FE4]/40"
                : "border-white/15 bg-[#13151B]"
            }`}
          >
            <span
              className={`inline-block h-4 w-4 rounded-[1px] transition-transform ${
                cloudEnabled
                  ? "translate-x-5 bg-[#C5B4FA]"
                  : "translate-x-1 bg-[#F2F2F5]/55"
              }`}
            />
          </button>
        </div>

        <div className="space-y-2 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]">
              Aktywny provider AI
            </span>
            <span className="text-[11px] text-[#F2F2F5]/50">
              Możesz w każdej chwili wrócić do lokalnej Ollamy
            </span>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <button
              type="button"
              data-testid="provider-select-ollama"
              disabled={updatingCloud || !onUpdateCloudConfig}
              aria-pressed={activeProvider === "ollama"}
              onClick={() => void onUpdateCloudConfig?.({ active_provider: "ollama" })}
              className={`rounded-[3px] border px-3 py-2 text-left transition disabled:opacity-50 ${
                activeProvider === "ollama"
                  ? "border-[#9275E8] bg-[#7B3FE4]/20 text-[#F2F2F5]"
                  : "border-white/10 bg-[#13151B] text-[#F2F2F5]/70 hover:border-white/25"
              }`}
            >
              <span className="block font-semibold">Lokalny (Ollama)</span>
              <span className="block text-[11px] text-[#F2F2F5]/55">
                Domyślny · dane pozostają na komputerze
              </span>
            </button>
            <button
              type="button"
              data-testid="provider-select-gemini"
              disabled={updatingCloud || !onUpdateCloudConfig || !canActivateGemini}
              aria-pressed={activeProvider === "gemini"}
              onClick={() => void onUpdateCloudConfig?.({ active_provider: "gemini" })}
              className={`rounded-[3px] border px-3 py-2 text-left transition disabled:cursor-not-allowed disabled:opacity-45 ${
                activeProvider === "gemini"
                  ? "border-[#E5A93C]/80 bg-[#E5A93C]/15 text-[#F2F2F5]"
                  : "border-white/10 bg-[#13151B] text-[#F2F2F5]/70 hover:border-[#E5A93C]/50"
              }`}
            >
              <span className="block font-semibold">Chmura (Google Gemini)</span>
              <span className="block text-[11px] text-[#F2F2F5]/55">
                {canActivateGemini
                  ? "Dane zapytań opuszczają komputer"
                  : "Wymaga włączenia i zapisanego klucza API"}
              </span>
            </button>
          </div>
        </div>

        <div className="space-y-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label
              htmlFor="cloud-gemini-model"
              className="font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]"
            >
              Model Google Gemini
            </label>
            <select
              id="cloud-gemini-model"
              aria-label="Model Google Gemini"
              data-testid="cloud-gemini-model-select"
              value={selectedGeminiModel}
              disabled={updatingCloud || !onUpdateCloudConfig}
              onChange={(e) => void onUpdateCloudConfig?.({ model: e.target.value })}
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
                data-testid="cloud-key-status"
                className={`rounded-[2px] border border-white/10 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] ${
                  apiKeyConfigured
                    ? "bg-[#5AC89A]/20 text-[#7FDAB3]"
                    : "bg-white/10 text-[#F2F2F5]/60"
                }`}
              >
                {apiKeyConfigured
                  ? `Klucz skonfigurowany${cloudState?.storage_backend ? ` (${cloudState.storage_backend})` : ""}`
                  : "Brak klucza"}
              </span>
            </div>

            <form
              onSubmit={(e) => void handleSaveCloudApiKey(e)}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                type="password"
                autoComplete="off"
                spellCheck={false}
                value={apiKeyInput}
                onChange={(e) => setApiKeyInput(e.target.value)}
                aria-label="Klucz API Google AI Studio (Gemini)"
                data-testid="cloud-api-key-input"
                placeholder={
                  apiKeyConfigured
                    ? "Wklej nowy klucz, aby nadpisać zapisany..."
                    : "Wklej klucz API Google AI Studio..."
                }
                className="min-w-[200px] flex-1 rounded-[3px] border border-white/15 bg-[#13151B] px-3 py-2 text-xs text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:border-[#9275E8] focus:outline-none"
              />
              <button
                type="submit"
                data-testid="cloud-save-key-btn"
                disabled={updatingCloud || !apiKeyInput.trim() || !onUpdateCloudConfig}
                className="aether-cut-sm bg-[#7B3FE4] px-3.5 py-2 font-mono text-[10px] font-bold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:bg-[#9275E8] disabled:opacity-50"
              >
                {updatingCloud ? "Zapisywanie..." : "Zapisz klucz"}
              </button>
            </form>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="cloud-test-connection-btn"
                disabled={testingCloud || updatingCloud || !apiKeyConfigured || !onTestCloudConnection}
                onClick={() => void onTestCloudConnection?.()}
                className="aether-cut-sm border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#D4C7FC] transition hover:bg-[#7B3FE4]/35 disabled:opacity-45"
              >
                {testingCloud ? "Testowanie..." : "Testuj połączenie"}
              </button>
              <button
                type="button"
                data-testid="cloud-clear-key-btn"
                disabled={updatingCloud || !apiKeyConfigured || !onUpdateCloudConfig}
                onClick={() => void onUpdateCloudConfig?.({ clear_api_key: true })}
                className="aether-cut-sm border border-[#E05A6D]/50 bg-[#E05A6D]/12 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/25 disabled:opacity-45"
              >
                Usuń klucz
              </button>
              <span className="text-[11px] text-[#F2F2F5]/45">
                Klucz nigdy nie jest zapisywany w przeglądarce, SQLite ani logach.
              </span>
            </div>

            {cloudTestResult && (
              <p
                data-testid="cloud-test-result"
                className={`rounded-[3px] border px-3 py-2 text-[11px] ${
                  cloudTestResult.ok
                    ? "border-[#5AC89A]/40 bg-[#5AC89A]/10 text-[#BFEFD9]"
                    : "border-[#E05A6D]/45 bg-[#E05A6D]/10 text-[#F4A6B0]"
                }`}
              >
                {cloudTestResult.message}
              </p>
            )}
          </div>
        </div>

        <div
          data-testid="cloud-privacy-notice"
          className="rounded-[3px] border border-[#E5A93C]/40 border-l-2 border-l-[#E5A93C] bg-[#E5A93C]/10 px-3.5 py-2.5 text-[11px] text-[#F2C97D]"
        >
          <strong className="font-mono text-[10px] font-semibold uppercase tracking-[0.1em]">
            Prywatność i transmisja danych:
          </strong>{" "}
          {cloudState?.warning ??
            aiStatus?.cloud_notice ??
            "Gdy aktywny jest provider Google Gemini, treść poleceń oraz bieżący kontekst rozmowy są przesyłane poza komputer do serwerów Google AI Studio (Gemini API). Podstawowe funkcje lokalne oraz Ollama działają bez chmury."}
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
                <span className="font-mono text-[10px] uppercase tracking-[0.08em] text-[#F2F2F5]/45">
                  Wake word: wyłączony (Push-to-Talk)
                </span>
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
