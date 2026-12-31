import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import type {
  AIStatusResponse,
  AIUsageResponse,
  DesktopSettings,
  DesktopSettingsUpdatePayload,
  DiagnosticsResponse,
  GeminiAIConfigUpdatePayload,
  GeminiAITestResult,
  AetherSpaceSettings,
  AetherSpaceStatus,
  HandSteeringSettingsUpdate,
  HandSteeringStatus,
  MemoryCategory,
  MemoryListResponse,
  PermissionsStatusResponse,
  PlaybookListResponse,
  PluginCandidateListResponse,
  PluginFactoryGeneratePayload,
  PluginListResponse,
  RegisteredToolInfo,
  RemindersResponse,
  StatusResponse,
  TaskRecord,
  VisionStatusResponse,
  VoiceSettingsUpdatePayload,
  VoiceStatusResponse,
} from "../types/system";
import { GeneralTab } from "./settings/GeneralTab";
import { SETTINGS_TABS, SettingsSidebar, type SettingsTabId } from "./settings/SettingsSidebar";
import { searchSettings, type SettingsEntry } from "./settings/searchIndex";
import { FIELD, SECONDARY_BUTTON, type Health } from "./settings/ui";

// Each tab is loaded when it is first opened.
const AutomationTab = lazy(async () => ({ default: (await import("./settings/AutomationTab")).AutomationTab }));
const DiagnosticsTab = lazy(async () => ({ default: (await import("./settings/DiagnosticsTab")).DiagnosticsTab }));
const GeminiTab = lazy(async () => ({ default: (await import("./settings/GeminiTab")).GeminiTab }));
const KnowledgeCard = lazy(async () => ({ default: (await import("./settings/KnowledgeCard")).KnowledgeCard }));
const MemorySettingsCard = lazy(async () => ({ default: (await import("./MemorySettingsCard")).MemorySettingsCard }));
const PermissionsTab = lazy(async () => ({ default: (await import("./settings/PermissionsTab")).PermissionsTab }));
const PlaybookSettingsCard = lazy(async () => ({ default: (await import("./PlaybookSettingsCard")).PlaybookSettingsCard }));
const PluginFactoryCard = lazy(async () => ({ default: (await import("./PluginFactoryCard")).PluginFactoryCard }));
const PluginSettingsCard = lazy(async () => ({ default: (await import("./PluginSettingsCard")).PluginSettingsCard }));
const VisionTab = lazy(async () => ({ default: (await import("./settings/VisionTab")).VisionTab }));
const VoiceTab = lazy(async () => ({ default: (await import("./settings/VoiceTab")).VoiceTab }));

const SAVED_MS = 2000;
const FIND_MS = 3000;
/** Requests of the self-contained cards that store a setting. */
const SAVING_METHOD = /^(update|save|set)[A-Z]/;

/** Scrolls to an option as soon as its lazily loaded tab shows it. */
function revealOption(label: string): () => void {
  const deadline = Date.now() + FIND_MS;
  const timer = window.setInterval(() => {
    const names = document.querySelectorAll<HTMLElement>("#settings-panel :is(h2, h3, p, label, legend)");
    const found = [...names].find((el) => el.textContent?.trim().startsWith(label));
    if (found || Date.now() > deadline) {
      window.clearInterval(timer);
    }
    found?.scrollIntoView?.({ block: "center" });
    found?.animate?.([{ opacity: 0.2 }, { opacity: 1 }], { duration: 700 });
  }, 60);
  return () => window.clearInterval(timer);
}

interface SettingsViewProps {
  /** Used by self-contained cards: standby, speech engines, computer control and automations. */
  transport?: AetherTransport;
  reminders?: RemindersResponse | null;
  onRemoveReminder?: (id: string) => void;
  onTaskStarted?: (task: TaskRecord) => void;
  onCaptureRegion?: () => void;
  onClearClipboardHistory?: () => Promise<void> | void;
  /** Data from a backup file has been added. */
  onImported?: () => void;
  onPreparePlugin?: (pluginId: string) => Promise<void> | void;
  onAcceptAndEnablePlugin?: (pluginId: string) => Promise<void> | void;
  onVoiceStatus?: (status: VoiceStatusResponse) => void;
  onVoicesChanged?: () => void;
  activeTab: SettingsTabId;
  onSelectTab: (tab: SettingsTabId) => void;
  aiUsage?: AIUsageResponse | null;
  speaking?: boolean;
  onEnterFloatingOrb?: () => void;
  onResetOrbPosition?: () => void;
  onTriggerKillSwitch?: () => void;
  status: StatusResponse | null;
  diagnostics: DiagnosticsResponse | null;
  aiStatus: AIStatusResponse | null;
  desktopSettings?: DesktopSettings | null;
  aetherSpaceStatus?: AetherSpaceStatus | null;
  handSteeringStatus?: HandSteeringStatus | null;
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
  updatingCamera?: boolean;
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
  onUpdateAetherSpace?: (payload: Partial<AetherSpaceSettings>) => Promise<void> | void;
  onUpdateHandSteering?: (payload: HandSteeringSettingsUpdate) => Promise<void> | void;
  onToggleHandSteering?: (enabled: boolean) => Promise<void> | void;
  onOpenAetherSpace?: () => void;
  onUpdateVoiceSettings?: (payload: VoiceSettingsUpdatePayload) => Promise<void> | void;
  onTestVoiceSpeak?: () => Promise<void> | void;
  onSpeak?: (text: string) => void;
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
  onOpenAudit?: () => void;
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
  transport: plainTransport,
  reminders = null,
  onRemoveReminder,
  onTaskStarted,
  onCaptureRegion,
  onImported,
  onClearClipboardHistory,
  onPreparePlugin,
  onAcceptAndEnablePlugin,
  onVoiceStatus,
  onVoicesChanged,
  activeTab,
  onSelectTab,
  aiUsage = null,
  speaking = false,
  onEnterFloatingOrb,
  onResetOrbPosition,
  onTriggerKillSwitch,
  status,
  diagnostics,
  aiStatus,
  desktopSettings = null,
  aetherSpaceStatus = null,
  handSteeringStatus = null,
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
  updatingCamera = false,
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
  onUpdateAIConfig: updateAIConfig,
  onTestAIConnection,
  onUpdateDesktopSettings: updateDesktopSettings,
  onUpdateAetherSpace: updateAetherSpace,
  onUpdateHandSteering: updateHandSteering,
  onToggleHandSteering,
  onOpenAetherSpace,
  onUpdateVoiceSettings: updateVoiceSettings,
  onTestVoiceSpeak,
  onSpeak,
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
  onToggleR1AutoAllow: toggleR1AutoAllow,
  onStartTrustedSession,
  onRevokeTrustedSession,
  onOpenAudit,
  onFilterMemory,
  onCreateMemory: createMemory,
  onUpdateMemory: updateMemory,
  onDeleteMemory,
  onClearMemoryCategory,
  onRefreshMemoryProbes,
  onRefreshPlaybooks,
  onDeletePlaybook,
}: SettingsViewProps) {
  const [savedSeq, setSavedSeq] = useState(0);
  const [query, setQuery] = useState("");
  const [target, setTarget] = useState<{ label: string } | null>(null);
  const errorRef = useRef(errorMessage);
  errorRef.current = errorMessage;
  useEffect(() => {
    if (savedSeq === 0) {
      return;
    }
    const timer = window.setTimeout(() => setSavedSeq(0), SAVED_MS);
    return () => window.clearTimeout(timer);
  }, [savedSeq]);
  useEffect(() => (target ? revealOption(target.label) : undefined), [target]);

  const markSaved = useCallback(() => setSavedSeq((prev) => prev + 1), []);
  /** The window's own handlers report a failure through `errorMessage` instead of throwing. */
  const saving =
    <A extends unknown[], R>(save: (...args: A) => Promise<R> | R) =>
    async (...args: A) => {
      const result = await save(...args);
      window.setTimeout(() => {
        if (!errorRef.current && result !== false) {
          markSaved();
        }
      });
      return result;
    };
  const transport = useMemo(
    () =>
      plainTransport &&
      new Proxy(plainTransport, {
        get(source, name) {
          const method: unknown = Reflect.get(source, name);
          return typeof name === "string" && SAVING_METHOD.test(name) && typeof method === "function"
            ? async (...args: unknown[]) => {
                const result: unknown = await Reflect.apply(method, source, args);
                markSaved();
                return result;
              }
            : method;
        },
      }),
    [markSaved, plainTransport]
  );
  const onUpdateAIConfig = updateAIConfig && saving(updateAIConfig);
  const onUpdateDesktopSettings = updateDesktopSettings && saving(updateDesktopSettings);
  const onUpdateAetherSpace = updateAetherSpace && saving(updateAetherSpace);
  const onUpdateHandSteering = updateHandSteering && saving(updateHandSteering);
  const onUpdateVoiceSettings = updateVoiceSettings && saving(updateVoiceSettings);
  const onToggleR1AutoAllow = saving(toggleR1AutoAllow);
  const onCreateMemory = saving(createMemory);
  const onUpdateMemory = saving(updateMemory);

  const found = searchSettings(query);
  const openEntry = (entry: SettingsEntry) => {
    setQuery("");
    onSelectTab(entry.tab);
    setTarget({ label: entry.label });
  };

  const voiceHealth: Health = !voiceStatus
    ? "warn"
    : !voiceStatus.settings.voice_enabled
      ? "off"
      : voiceStatus.audio_output_available && voiceStatus.tts_engine.available
        ? "ok"
        : "warn";
  const health: Partial<Record<SettingsTabId, Health>> = {
    ai: aiStatus?.status === "ready" ? "ok" : "warn",
    voice: voiceHealth,
    vision: visionStatus?.capture_available && visionStatus.ocr_available ? "ok" : "warn",
  };
  const tab = SETTINGS_TABS.find((item) => item.id === activeTab) ?? SETTINGS_TABS[0];

  return (
    <section
      aria-label={tab.id === "plugins" ? "Wtyczki" : "Ustawienia i diagnostyka"}
      className="aether-settings @container flex min-h-0 w-full flex-1 flex-col"
    >
      <div className="flex min-h-0 flex-1 flex-col @2xl:flex-row">
      {tab.id !== "plugins" && <SettingsSidebar active={tab.id} health={health} onSelect={onSelectTab} />}

      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      {tab.id !== "plugins" && (
        <div className="aether-panel-enter relative z-10 flex shrink-0 items-center gap-3 px-5 pt-4 pb-3 @3xl:px-8">
          <input
            type="search"
            aria-label="Szukaj w ustawieniach"
            data-testid="settings-search"
            placeholder="Szukaj, np. xtts, blur, prywatność…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && found[0]) {
                openEntry(found[0]);
              } else if (e.key === "Escape" && query) {
                e.preventDefault();
                setQuery("");
              }
            }}
            className={`${FIELD} w-full max-w-sm`}
          />
          <span role="status" data-testid="settings-saved" className="text-xs whitespace-nowrap text-ok-text">
            {savedSeq > 0 && !errorMessage && "Zapisano ✓"}
          </span>
          {query.trim() && (
            <div
              data-testid="settings-results"
              className="aether-tile-enter absolute top-full left-5 mt-1.5 max-h-80 w-[min(24rem,calc(100%-2.5rem))] overflow-y-auto rounded-xl border border-edge-strong bg-menu p-1.5 text-xs @3xl:left-8"
            >
              {found.length === 0 && <p className="px-3 py-2 text-muted">Nie ma takiej opcji.</p>}
              {found.map((entry) => (
                <button
                  key={`${entry.tab}:${entry.label}`}
                  type="button"
                  onClick={() => openEntry(entry)}
                  className="flex w-full items-baseline justify-between gap-3 rounded-lg px-3 py-2 text-left lit-tint/8"
                >
                  <span>{entry.label}</span>
                  <span className="shrink-0 text-[11px] text-muted">
                    {SETTINGS_TABS.find((item) => item.id === entry.tab)?.label}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
      {errorMessage && (
        <p role="alert" className="mx-5 mt-3 shrink-0 rounded-lg bg-danger/12 px-4 py-3 text-xs text-danger-text @3xl:mx-8">
          {errorMessage}
        </p>
      )}

      <div
        key={tab.id}
        id="settings-panel"
        {...(tab.id === "plugins"
          ? {}
          : { role: "tabpanel", "aria-labelledby": `settings-tab-${tab.id}` })}
        data-testid="settings-panel"
        className="aether-panel-enter relative min-h-0 min-w-0 flex-1 overflow-y-auto px-5 py-6 @3xl:px-8"
      >
        <div className={`@container w-full space-y-4 ${tab.id === "plugins" ? "mx-auto max-w-5xl" : "max-w-3xl"}`}>
          <header className="flex flex-wrap items-start justify-between gap-3 pb-1">
            <div className="min-w-0">
              {/* The bar over the workspace already says "Wtyczki". */}
              <h1 className={tab.id === "plugins" ? "sr-only" : "text-lg font-semibold"}>{tab.label}</h1>
              <p className="mt-0.5 text-[13px] text-muted">{tab.description}</p>
            </div>
            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              className={SECONDARY_BUTTON}
            >
              {loading ? "Sprawdzanie..." : tab.id === "diagnostics" ? "Odśwież diagnostykę" : "Odśwież"}
            </button>
          </header>

          <Suspense fallback={<p role="status">Wczytuję…</p>}>
          {tab.id === "general" && (
            <GeneralTab
              transport={transport}
              onImported={onImported}
              settings={desktopSettings}
              busy={updatingDesktopSettings}
              onUpdate={onUpdateDesktopSettings}
              onEnterFloatingOrb={onEnterFloatingOrb}
              onResetOrbPosition={onResetOrbPosition}
              onTriggerKillSwitch={onTriggerKillSwitch}
              onClearClipboardHistory={onClearClipboardHistory}
            />
          )}
          {tab.id === "ai" && (
            <GeminiTab
              transport={transport}
              aiStatus={aiStatus}
              usage={aiUsage}
              updating={updatingAI}
              testing={testingAI}
              testResult={aiTestResult}
              onUpdate={onUpdateAIConfig}
              onTest={onTestAIConnection}
            />
          )}
          {tab.id === "voice" && (
            <VoiceTab
              transport={transport}
              onVoiceStatus={onVoiceStatus}
              onVoicesChanged={onVoicesChanged}
              voiceStatus={voiceStatus}
              updating={updatingVoice}
              speaking={speaking}
              feedback={voiceFeedback}
              onUpdate={onUpdateVoiceSettings}
              onTestSpeak={onTestVoiceSpeak}
              onInterrupt={onInterruptVoice}
            />
          )}
          {tab.id === "vision" && (
            <VisionTab
              visionStatus={visionStatus}
              space={aetherSpaceStatus}
              steering={handSteeringStatus}
              updating={updatingCamera}
              onUpdateSpace={onUpdateAetherSpace}
              onUpdateSteering={onUpdateHandSteering}
              onToggleSteering={onToggleHandSteering}
              onOpenSpace={onOpenAetherSpace}
              onCaptureRegion={onCaptureRegion}
            />
          )}
          {tab.id === "automation" && transport?.getScenes && onRemoveReminder && onTaskStarted && (
            <AutomationTab
              transport={transport}
              reminders={reminders}
              onRemoveReminder={onRemoveReminder}
              onTaskStarted={onTaskStarted}
              onSpeak={onSpeak}
              desktopSettings={desktopSettings}
              updatingDesktopSettings={updatingDesktopSettings}
              pushToTalk={voiceStatus?.settings.push_to_talk_shortcut}
              onUpdateDesktopSettings={onUpdateDesktopSettings}
            />
          )}
          {tab.id === "memory" && (
            <>
              {transport?.getKnowledge && <KnowledgeCard transport={transport} />}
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
            </>
          )}
          {tab.id === "permissions" && (
            <PermissionsTab
              transport={transport}
              permissions={permissionsStatus}
              tools={registeredTools}
              updating={updatingPermissions}
              onToggleR1AutoAllow={onToggleR1AutoAllow}
              onStartTrustedSession={onStartTrustedSession}
              onRevokeTrustedSession={onRevokeTrustedSession}
              onOpenAudit={onOpenAudit}
            />
          )}
          {tab.id === "plugins" && (
            <>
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
                    transport={transport}
                    onTaskStarted={onTaskStarted}
                    onPrepare={onPreparePlugin}
                    onAcceptAndEnable={onAcceptAndEnablePlugin}
                    onRefresh={onRefreshPlugins}
                    onValidate={onValidatePlugin}
                    onTest={onTestPlugin}
                    onAccept={onAcceptPlugin}
                    onEnable={onEnablePlugin}
                    onDisable={onDisablePlugin}
                    onRevoke={onRevokePlugin}
                  />
                )}

              {onInstallPluginCandidate && onRejectPluginCandidate && (
                <PluginFactoryCard
                  variant="settings"
                  candidatesData={pluginCandidatesData}
                  loading={loadingPluginCandidates}
                  generating={generatingPlugin}
                  actionCandidateId={pluginFactoryActionId}
                  geminiConfigured={Boolean(aiStatus?.api_key_configured)}
                  errorMessage={pluginFactoryError}
                  feedbackMessage={pluginFactoryFeedback}
                  onRefresh={onRefreshPluginCandidates}
                  onGenerate={onGeneratePluginCandidate}
                  onInstall={onInstallPluginCandidate}
                  onReject={onRejectPluginCandidate}
                />
              )}
            </>
          )}
          {tab.id === "diagnostics" && (
            <DiagnosticsTab transport={transport} status={status} diagnostics={diagnostics} />
          )}
          </Suspense>
        </div>
      </div>
      </div>
      </div>
    </section>
  );
}
