import { lazy, Suspense } from "react";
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
import { SECONDARY_BUTTON, type Health } from "./settings/ui";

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
  transport,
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
  onUpdateAIConfig,
  onTestAIConnection,
  onUpdateDesktopSettings,
  onUpdateAetherSpace,
  onUpdateHandSteering,
  onToggleHandSteering,
  onOpenAetherSpace,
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
      aria-label="Ustawienia i diagnostyka"
      className="aether-settings flex min-h-0 w-full flex-1 flex-col md:flex-row"
    >
      <SettingsSidebar active={tab.id} health={health} onSelect={onSelectTab} />

      <div
        key={tab.id}
        id="settings-panel"
        role="tabpanel"
        aria-labelledby={`settings-tab-${tab.id}`}
        data-testid="settings-panel"
        className="relative min-h-0 min-w-0 flex-1 overflow-y-auto px-5 py-6 md:px-8"
      >
        <div className="w-full max-w-3xl space-y-4">
          <header className="flex flex-wrap items-start justify-between gap-3 pb-1">
            <div className="min-w-0">
              <h1 className="text-lg font-semibold">{tab.label}</h1>
              <p className="mt-0.5 text-[13px] text-[#F2F2F5]/60">{tab.description}</p>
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

          {errorMessage && (
            <p role="alert" className="rounded-lg bg-[#E05A6D]/12 px-4 py-3 text-xs text-[#F4A6B0]">
              {errorMessage}
            </p>
          )}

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
    </section>
  );
}
