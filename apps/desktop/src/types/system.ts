export type OrbState =
  | "sleeping"
  | "idle"
  | "listening"
  | "thinking"
  | "planning"
  | "executing"
  | "speaking"
  | "awaiting_approval"
  | "paused"
  | "completed"
  | "error";

export type AppView = "assistant" | "plugins" | "aetherspace" | "activity" | "settings" | "hud" | "audit" | "vault";

export type MemoryCategory = "user" | "project" | "system";

export type TaskStatus =
  | "pending"
  | "planning"
  | "running"
  | "waiting_for_approval"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled";

export type StepStatus =
  | "pending"
  | "ready"
  | "running"
  | "waiting_for_approval"
  | "completed"
  | "failed"
  | "skipped"
  | "cancelled";

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
}

export type RiskLevel = "R0" | "R1" | "R2" | "R3" | "R4";

export interface DatabaseStats {
  db_path: string;
  exists: boolean;
  sqlite_version: string;
  schema_version?: number;
  session_count: number;
  event_count: number;
  task_count?: number;
  message_count?: number;
  security_event_count?: number;
  memory_count?: number;
}

export interface ActivityEvent {
  id: number;
  session_id: string | null;
  event_type: string;
  source: string;
  message: string;
  created_at: string;
}

export interface StatusResponse {
  status: string;
  orb_state: OrbState;
  version: string;
  host: string;
  port: number;
  session_id: string;
  uptime_seconds: number;
  database: DatabaseStats;
  recent_events: ActivityEvent[];
}

export interface ToolCheck {
  name: string;
  available: boolean;
  version: string | null;
  path: string | null;
  details: string | null;
}

export interface DiagnosticsResponse {
  collected_at: string;
  platform: {
    system: string;
    release: string;
    machine: string;
  };
  readiness: {
    core_backend: boolean;
    local_ai?: boolean;
    voice_stt?: boolean;
    voice_tts?: boolean;
    vision_capture?: boolean;
    vision_ocr?: boolean;
  };
  plugins?: {
    discovered: number;
    enabled: number;
  };
  database: DatabaseStats;
  tools: ToolCheck[];
}

export interface StepVerificationInfo {
  verified: boolean;
  condition: string;
  details: string;
  verified_at: string;
}

export interface StepRepairInfo {
  attempted: boolean;
  attempts_count: number;
  actions: string[];
  reverification: string | null;
}

export interface TaskErrorReport {
  step_index: number;
  step_title: string;
  tool_name: string | null;
  action_type: string;
  error_excerpt: string;
  repair_attempts: string[];
  reverification_result: string | null;
  possible_causes: string[];
  suggested_solutions: string[];
  system_state_changed: boolean;
}

export interface TaskStep {
  id: string;
  task_id: string;
  step_index: number;
  title: string;
  description: string;
  intent?: string;
  success_condition?: string;
  depends_on?: number[];
  mutates_state?: boolean;
  output_key?: string | null;
  condition_type?: string;
  action_type: string;
  tool_name?: string | null;
  status: StepStatus;
  result: Record<string, unknown> | null;
  verification?: StepVerificationInfo | null;
  repair?: StepRepairInfo | null;
  error: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface ApprovalRequestRecord {
  id: string;
  task_id: string;
  step_id: string;
  tool_name: string;
  operation_summary: string;
  target_resources: string[];
  expected_effect: string;
  risk_level: RiskLevel;
  reversible: boolean;
  sends_data_externally: boolean;
  arguments: Record<string, unknown>;
  status: "pending" | "approved" | "denied" | "consumed" | "cancelled";
  decision_reason: string | null;
  created_at: string;
  decided_at: string | null;
  consumed_at: string | null;
}

export interface TrustedSessionRecord {
  id: string;
  scope_path: string;
  allowed_tools: string[];
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  remaining_seconds: number;
}

export interface SecurityEventRecord {
  id: number;
  session_id: string | null;
  task_id: string | null;
  step_id: string | null;
  tool_name: string | null;
  risk_level: RiskLevel | null;
  decision: string;
  reason: string;
  created_at: string;
}

export interface RegisteredToolInfo {
  name: string;
  title: string;
  description: string;
  risk_level: RiskLevel;
  required_capabilities: string[];
  reversible: boolean;
  sends_data_externally: boolean;
  timeout_seconds: number;
  available: boolean;
  availability_details: string | null;
}

export interface PermissionsStatusResponse {
  policy: {
    r0_auto_allow: boolean;
    r1_auto_allow: boolean;
    r2_requires_approval_or_trusted_session: boolean;
    r3_always_requires_approval: boolean;
    r4_blocked: boolean;
  };
  trusted_session: TrustedSessionRecord | null;
  pending_approvals: ApprovalRequestRecord[];
  recent_security_events: SecurityEventRecord[];
  allowed_scopes?: {
    read_roots: string[];
    write_roots: string[];
  };
}

export interface TaskRecord {
  id: string;
  session_id: string | null;
  command: string;
  title: string;
  task_type: string;
  status: TaskStatus;
  current_step_index: number | null;
  current_step: TaskStep | null;
  steps: TaskStep[];
  progress: {
    completed_steps: number;
    total_steps: number;
  };
  pending_approval?: ApprovalRequestRecord | null;
  created_at: string;
  started_at: string | null;
  paused_at?: string | null;
  completed_at: string | null;
  result: Record<string, unknown> | null;
  error: string | null;
  error_report?: TaskErrorReport | null;
  recovery_pending?: boolean;
  /** What the Orb slides out for this task; usually nothing. */
  orbital_widget?: OrbitalWidget | null;
}

/** Bars by the floating Orb. `null` in a measurement means that it is not known yet. */
export type OrbitalWidget =
  | { kind: "telemetry"; cpu_percent?: number | null; ram_percent?: number | null; gpu_temperature_c?: number | null }
  | { kind: "audio"; program: string | null; volume: number | null; muted: boolean | null }
  | { kind: "timer"; timer_id: string }
  | { kind: "media" }
  | { kind: "task_progress"; label: string; step: number; total: number };

export interface OrbitalAudio {
  volume: number | null;
  muted: boolean | null;
  microphone_muted: boolean;
}

export interface MachineLoad {
  cpu_percent: number | null;
  ram_percent: number | null;
  ram_used_gb: number | null;
  ram_total_gb: number | null;
  gpu_temperature_c: number | null;
  disk_free_gb: number | null;
}

export interface HudData {
  at: number;
  load: MachineLoad;
  processes: Array<{ name: string; pid: number; cpu_percent: number; ram_mb: number }>;
  ports: Array<{ port: number; process: string | null; pid: number | null }>;
  microphone: MicrophoneState;
  timers: ReminderItem[];
}

export type RiskLevelId = "R0" | "R1" | "R2" | "R3" | "R4";

export interface AuditData {
  events: Array<{
    id: number | string;
    tool_name: string | null;
    risk_level: string | null;
    decision: string;
    reason: string | null;
    created_at: string;
  }>;
  levels: Record<RiskLevelId, number>;
  blocked_r4: number;
  masked_secrets: number;
  undo: Array<{ id: "files" | "layout"; risk: string; target: string }>;
}

export type VaultKind = "note" | "checklist" | "snippet";

export interface VaultNote {
  id: number;
  kind: VaultKind;
  title: string;
  content: string;
  tags: string[];
  pinned: boolean;
  updated_at: string | number;
}

export interface VaultNoteInput {
  content: string;
  title?: string;
  /** Separated with spaces. */
  tags?: string;
  kind?: VaultKind;
  pinned?: boolean;
  note_id?: number;
}

/** A tool either ran at once or waits as a task for consent. */
export interface ToolRun {
  result?: Record<string, unknown>;
  task?: TaskRecord;
}

export interface MemoryEntryRecord {
  id: string;
  category: MemoryCategory;
  key: string;
  title: string;
  content: string;
  metadata: Record<string, unknown>;
  source: string;
  confirmed: boolean;
  created_at: string;
  updated_at: string;
  verified_at: string | null;
  is_stale?: boolean;
  age_seconds?: number | null;
}

export interface MemoryListResponse {
  entries: MemoryEntryRecord[];
  counts: {
    user: number;
    project: number;
    system: number;
    tasks: number;
  };
  matching_tasks: TaskRecord[];
}

export interface PlaybookItem {
  id: string;
  trigger_pattern: string;
  steps: string[];
  avoid_errors: string;
  success_count: number;
  created_at: string;
  updated_at: string;
}

export interface PlaybookListResponse {
  playbooks: PlaybookItem[];
  total: number;
}

export interface PlaybookCreatePayload {
  trigger_pattern: string;
  steps: string[];
  avoid_errors?: string;
}

export interface PlaybookDeleteResponse {
  deleted: boolean;
  id: string;
}

export interface EnvironmentResumeCheck {
  ready_to_resume: boolean;
  workspace_dir: string;
  workspace_exists: boolean;
  project_root: string;
  project_root_exists: boolean;
  git_branch: string | null;
  git_dirty_files_count: number;
  missing_prerequisite_files: string[];
  unavailable_tools: string[];
  warnings: string[];
  checked_at: string;
}

export interface SessionRecoveryResponse {
  recoverable_task: TaskRecord | null;
  environment_check: EnvironmentResumeCheck | null;
}

export type AIProviderId = "gemini";

export type GeminiProviderStatus = "not_configured" | "ready" | "error";

/** Length of chat replies, stored by the backend. */
export type ResponseStyle = "short" | "normal" | "detailed";
export type PersonaId = "konkret" | "nauczyciel" | "senior_dev" | "minimal";
/** How the assistant speaks everywhere; stored only by the backend. */
export type PersonaMode = "protocol" | "concise" | "natural";
export type ChatModeId = "rubberduck" | "roast_code" | "decide";
export type XPSource = "task" | "routine" | "focus" | "blitz" | "mode" | "brief";

export interface AutostartStatus {
  enabled: boolean;
  command: string | null;
  disabled_in_task_manager: boolean;
  stale: Array<{ name: string; command: string; problem: string }>;
  /** Why autostart cannot be switched on here, for example in a development build. */
  blocked_reason: string | null;
}

export type LanguageChoice = "auto" | "pl" | "en";

export interface LanguageStatus {
  choice: LanguageChoice;
  language: "pl" | "en";
  source: "user" | "installer" | "system";
}

export type OrbSkin = "default" | "obsidian-eclipse" | "cryo-prism" | "solar-ember" | "ghost-violet";
export type OrbEyeStyle = "classic" | "round" | "narrow" | "soft";

export interface HostActionStep {
  title: string;
  risk: "R0" | "R1" | "R2" | "R3";
}

/** A person seen by the Room Sentinel extension; the picture is there until the alert is closed. */
export interface SentinelDetection {
  id: number;
  /** Seconds since 1970. */
  at: number;
  confidence: number;
  jpeg: string | null;
}

export interface HostActionPreview {
  action: string;
  risk: "R0" | "R2" | "R3";
  steps: HostActionStep[];
}

export interface HostActionResult {
  action: string;
  result: Record<string, unknown>;
  task?: TaskRecord | null;
}

export interface XPHistoryEntry {
  kind: "earned" | "spent";
  /** Where the points came from, or the id of the extension they were spent on. */
  source: string;
  points: number;
  at: number;
}

export interface XPStats {
  xp: number;
  xp_total?: number;
  xp_spent?: number;
  xp_available?: number;
  unlocked?: string[];
  today_points?: number;
  daily_limit?: number;
  history?: XPHistoryEntry[];
  level: number;
  next_level_xp: number;
  level_progress: number;
  streak_days: number;
  last_active_day: string | null;
  counts: Partial<Record<XPSource, number>>;
}

export interface ScreenPickImage {
  cancelled: boolean;
  width: number;
  height: number;
  image_base64: string | null;
}

export interface GeminiAIConfigUpdatePayload {
  model?: string;
  api_key?: string | null;
  clear_api_key?: boolean;
  response_style?: ResponseStyle;
  persona?: PersonaId;
  persona_mode?: PersonaMode;
}

export interface GeminiAITestResult {
  ok: boolean;
  provider: "gemini";
  model: string;
  message: string;
  models: string[];
}

export interface AIStatusResponse {
  provider: "gemini";
  api_key_configured: boolean;
  storage_backend: string;
  base_url: string;
  configured_model: string;
  selected_model: string;
  available_models: string[];
  provider_available: boolean;
  model_available: boolean;
  ready: boolean;
  status: GeminiProviderStatus;
  status_message: string | null;
  warning: string | null;
  privacy_notice?: string | null;
  local_execution_notice?: string | null;
  response_style?: ResponseStyle;
  persona?: PersonaId;
  persona_mode?: PersonaMode;
  capabilities: {
    streaming: boolean;
    local: boolean;
    requires_network: boolean;
  };
}

export interface ConversationMessage {
  id: string;
  conversation_id: string;
  role: "system" | "user" | "assistant";
  content: string;
  model: string | null;
  created_at: string;
  provider?: string | null;
}

export interface ConversationResponse {
  conversation: {
    id: string;
    title: string;
    created_at: string;
    updated_at: string;
  };
  messages: ConversationMessage[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  pinned?: boolean;
}

export interface ConversationListResponse {
  current_id: string | null;
  conversations: ConversationSummary[];
}

export interface ComputerSettings {
  available: boolean;
  dry_run: boolean;
  files_root: string | null;
}

export interface ReminderItem {
  id: string;
  kind: "timer" | "reminder" | "pomodoro";
  text: string;
  created_at: number;
  /** Epoch seconds. */
  due_at: number;
  status: string;
  late: boolean;
  total_seconds?: number | null;
  /** Seconds left of a paused countdown. */
  paused_left?: number | null;
  cycle?: PomodoroCycle | null;
}

export interface PomodoroCycle {
  phase: "work" | "break";
  round: number;
  rounds: number;
}

export interface RemindersResponse {
  now: number;
  active: ReminderItem[];
  paused?: ReminderItem[];
  due: ReminderItem[];
  /** Rare warnings of the optional system monitor and the reminder during a focus session. */
  alerts?: SystemAlert[];
  /** Unread entries in the notification center. */
  unread?: number;
  dnd?: DndStatus;
  /** Focus sounds asked for by a scene; `seq` grows with each request. */
  ambience?: { seq: number; playing: boolean };
}

export type RoutineAction = "daily_brief" | "habit_reminder" | "flashcard_nudge" | "system_health";
export type RoutineSchedule =
  /** `days`: 0 is Monday; used only by `weekly`. */
  | { kind: "daily" | "weekly"; time: string; days: number[] }
  | { kind: "interval"; hours: number };

export interface RoutineInput {
  name: string;
  action: RoutineAction;
  schedule: RoutineSchedule;
  speak: boolean;
}

export interface Routine extends RoutineInput {
  id: string;
  enabled: boolean;
  next_run_at: number;
  last_run_at: number | null;
  last_result: { ok: boolean; title: string; content: string; spoken: string } | null;
}

export interface RoutinesResponse {
  routines: Routine[];
  greeting: boolean;
  actions: Array<{ id: RoutineAction; title: string; plugin: string | null; ready: boolean }>;
}

export interface SystemAlert {
  id: string;
  kind: string;
  text: string;
  at: number;
  orbital_widget?: OrbitalWidget;
}

/** Saved window layout; the backend keeps only program names and positions, never window titles. */
export interface Workspace {
  id: string;
  name: string;
  volume: number | null;
  preferences: Record<string, unknown> | null;
  programs: string[];
  window_count: number;
}

export interface ClipboardHistoryEntry {
  id: string;
  preview: string;
  chars: number;
  source: string | null;
  at: number;
}

export interface ClipboardHistoryResponse {
  enabled: boolean;
  entries: ClipboardHistoryEntry[];
}

export interface ScreenRegion {
  ref: string;
  width: number;
  height: number;
}

export type RegionAnalysisResponse = { result: VisionAnalysisResponse } | { task: TaskRecord };

export type VoiceEffect = "aether_ai" | "natural" | "assistant" | "robot" | "radio";

export interface VoiceLevel {
  state: "speaking" | "listening" | "idle";
  /** Loudness from 0 to 1. */
  level: number;
}

export interface SceneStep {
  tool: string;
  args: Record<string, unknown>;
}

export interface Scene {
  id: string;
  name: string;
  steps: SceneStep[];
}

export interface CommandRouteRequest {
  command: string;
}

export interface CommandRouteResponse {
  route?: "task" | "chat" | "navigate";
  view?: AppView;
  message?: string;
  reason?: string;
  source?: string;
  tool_name?: string | null;
  tool_names?: string[];
  step_count?: number;
  rejected_tool?: string | null;
}

export type AIChatStreamEvent =
  | {
      event: "meta";
      data: {
        conversation_id: string;
        user_message: ConversationMessage;
        model: string;
        warning: string | null;
        provider?: string;
      };
    }
  | {
      event: "token";
      data: {
        delta: string;
        model: string;
        provider?: string;
      };
    }
  | {
      event: "done";
      data: {
        conversation_id: string;
        assistant_message: ConversationMessage;
        model: string;
        eval_count: number | null;
        provider?: string;
        /** The backend read this reply aloud (or was interrupted while doing so). */
        speech_handled?: boolean;
      };
    }
  | {
      event: "error";
      data: {
        detail: string;
      };
    };

export type VoiceState = "idle" | "listening" | "processing" | "speaking";

export interface VoiceProfile {
  id: string;
  name: string;
  language: string;
  engine: string;
  available: boolean;
  /** Text read with this voice is sent to an external service. */
  online?: boolean;
}

export interface VoiceEngineCapability {
  name: string;
  available: boolean;
  reason: string | null;
}

/** `app` follows the language of the interface; `auto` recognizes Polish or English in every utterance. */
export type SttLanguage = "app" | "pl" | "en" | "auto";

export interface SttStatus {
  engine: string;
  model: string | null;
  compute_type: string | null;
  beam_size: number | null;
  wake_model?: string | null;
  wake_beam_size?: number | null;
  wake_ready?: boolean;
  fast_wake_stt?: boolean;
  installed: boolean;
  ready: boolean;
  size_mb: number | null;
  downloading: boolean;
  percent: number | null;
  error: string | null;
  language: "pl" | "en" | "auto";
  last_language: string | null;
  /** What the microphone really delivers; null until it was opened. */
  sample_rate: number | null;
}

export interface VoiceSettings {
  stt_language?: SttLanguage;
  fast_wake_stt?: boolean;
  voice_enabled: boolean;
  default_voice_id: string;
  speech_rate: number;
  volume: number;
  conversation_mode: boolean;
  push_to_talk_shortcut: string;
  wake_word_enabled?: boolean;
  wake_word_sensitivity?: number;
  wake_alias_enabled?: boolean;
  double_clap_enabled?: boolean;
  clap_sensitivity?: number;
  auto_speak_replies?: boolean;
  standby_autostart?: boolean;
  voice_effect?: VoiceEffect;
  /** `null` follows the Windows default microphone. */
  input_device?: string | null;
  mic_sounds?: boolean;
  normalize_speech?: boolean;
  pronunciation_map?: Record<string, string>;
}

export interface InputDevice {
  name: string;
  is_default: boolean;
}

export interface InputLevel {
  /** 0–1; ordinary speech reaches about 0.4. */
  level: number;
  /** The microphone is open but has sent nothing except zeros. */
  silent: boolean;
  /** Louder than the microphone can carry, so words get distorted. */
  clipping?: boolean;
  sample_rate?: number | null;
}

export interface VoiceSettingsUpdatePayload {
  stt_language?: SttLanguage;
  fast_wake_stt?: boolean;
  voice_enabled?: boolean;
  default_voice_id?: string;
  speech_rate?: number;
  volume?: number;
  conversation_mode?: boolean;
  push_to_talk_shortcut?: string;
  wake_word_enabled?: boolean;
  wake_word_sensitivity?: number;
  wake_alias_enabled?: boolean;
  double_clap_enabled?: boolean;
  clap_sensitivity?: number;
  auto_speak_replies?: boolean;
  standby_autostart?: boolean;
  voice_effect?: VoiceEffect;
  /** An empty string goes back to the Windows default. */
  input_device?: string;
  mic_sounds?: boolean;
  normalize_speech?: boolean;
  pronunciation_map?: Record<string, string>;
}

/** Local "Hej AETHER" listener; audio is never stored, only the last recognized phrase. */
export interface StandbyStatus {
  enabled: boolean;
  listening: boolean;
  testing: boolean;
  available: boolean;
  reason: string | null;
  last_phrase: string | null;
  last_matched: boolean | null;
  last_heard_at: string | null;
}

export interface StandbyTestResult {
  heard: string | null;
  matched: boolean;
  message: string;
  /** Everything that was recognized, and in which language. */
  transcript?: string | null;
  language?: string | null;
  level?: number;
  device?: string | null;
}

export interface TTSEngineInfo {
  id: string;
  name: string;
  privacy: "offline" | "cloud";
  ready: boolean;
  detail: string;
}

export interface PiperVoiceInfo {
  id: string;
  name: string;
  installed: boolean;
  size_mb: number;
  downloading: boolean;
  percent: number | null;
  error: string | null;
}

/** The free local voice; `ready` means that its model is on this computer. */
export interface SupertonicState {
  installed: boolean;
  ready: boolean;
  size_mb: number;
  downloading: boolean;
  percent: number | null;
  error: string | null;
}

export interface TTSOverview {
  engines: TTSEngineInfo[];
  gemini: { key_configured: boolean; model: string | null; models: string[] };
  elevenlabs: { key_configured: boolean; voice_id: string | null; voice_count: number };
  piper: { installed: boolean; voices: PiperVoiceInfo[] };
  supertonic?: SupertonicState | null;
  message: string | null;
}

export interface TTSConfigPayload {
  gemini_tts_model?: string;
  elevenlabs_api_key?: string;
  clear_elevenlabs_api_key?: boolean;
  elevenlabs_voice_id?: string;
}

/** The user's own XTTS-v2 server on this computer; `online: false` only means it is not running. */
export interface XttsStatus {
  url: string;
  language: "pl" | "en";
  voice: string;
  voices: string[];
  online: boolean;
  device: "cuda" | "cpu" | null;
  model_loaded: boolean;
}

export type XttsConfigPayload = Partial<Pick<XttsStatus, "url" | "language" | "voice">>;

export interface WakeEventRecord {
  seq: number;
  source: "wake_word" | "double_clap" | "push_to_talk";
  timestamp: string;
}

export interface VoiceStatusResponse {
  state: VoiceState;
  session_active: boolean;
  session_id: string | null;
  microphone_active: boolean;
  speaking: boolean;
  conversation_mode: boolean;
  wake_word_enabled: boolean;
  double_clap_enabled?: boolean;
  wake_word_engine?: VoiceEngineCapability | null;
  last_wake_event?: WakeEventRecord | null;
  audio_input_available: boolean;
  audio_output_available: boolean;
  stt_engine: VoiceEngineCapability;
  tts_engine: VoiceEngineCapability;
  settings: VoiceSettings;
  voices: VoiceProfile[];
  last_transcript: string | null;
  last_spoken_text: string | null;
  current_spoken_text?: string | null;
  /** Engine really heard in the latest speech, a fallback included. */
  last_engine?: string | null;
  last_voice_id?: string | null;
  last_error: string | null;
  /** Increments with each utterance transcribed from the local microphone. */
  transcript_seq?: number;
  live_microphone?: boolean;
  wake_monitor_active?: boolean;
  wake_monitor_reason?: string | null;
  audio_input_device?: string | null;
  audio_input_reason?: string | null;
  audio_output_device?: string | null;
  audio_output_reason?: string | null;
  standby?: StandbyStatus | null;
  stt?: SttStatus | null;
}

export interface VoiceSpeakPayload {
  text: string;
  voice_id?: string;
  speech_rate?: number;
  volume?: number;
  /** false = play in the background; poll `speaking` in the voice status. */
  wait?: boolean;
  /** Only for this text; the saved settings do not change. */
  language?: "pl" | "en";
  voice_effect?: VoiceEffect;
  /** An answer of the assistant: the Protocol manner reads tables, lists and code as a short report. */
  reply?: boolean;
}

/** Real read-only measurements; a part that failed is `null`. */
export interface OpenedReference {
  opened: boolean;
  url: string;
  risk: "R1";
  /** True in automated runs, when no tab is really opened. */
  dry_run: boolean;
}

export interface LiveSnapshot {
  system: {
    cpu_percent: number;
    ram_percent: number;
    ram_used_gb: number;
    ram_total_gb: number;
    disk: string;
    disk_free_gb: number;
    disk_total_gb: number;
    processes: number;
    apps: string[];
    hidden_windows: number;
  } | null;
  audit: {
    files: { python: number; typescript: number; rust: number };
    tests: number;
    branch: string | null;
    commit: string | null;
    packages: number;
    verified_packages: number;
    ast_valid: boolean;
    exit_code: number;
    duration_ms: number;
  } | null;
  redaction: { before: string; after: string; masked: boolean } | null;
  r4: { target: string; tool: string; blocked: boolean; risk: string | null; reason: string } | null;
  errors: Record<string, string>;
  elapsed_ms: number;
}

export interface VoiceSpeakResponse {
  started?: boolean;
  spoken: boolean;
  interrupted: boolean;
  fallback_to_browser_tts: boolean;
  text: string;
  voice_id: string;
  speech_rate: number;
  volume: number;
  status: VoiceStatusResponse;
}

export interface VoiceUtterancePayload {
  transcript?: string;
  audio_base64?: string;
  mime_type?: string;
}

export interface VoiceUtteranceResponse {
  transcript: string;
  engine: string;
  confidence: number | null;
  status: VoiceStatusResponse;
}

export type VisionMode = "general" | "explain_error" | "ocr_only";

export interface VisionStatusResponse {
  background_recording: boolean;
  cloud_upload_default: boolean;
  capture_available: boolean;
  capture_engine: string;
  capture_reason: string | null;
  ocr_available: boolean;
  ocr_engine: string;
  ocr_reason: string | null;
  last_analysis_at: string | null;
  last_error: string | null;
}

export interface DetectedErrorObservation {
  kind: string;
  excerpt: string;
  possible_cause: string;
  suggested_steps: string[];
}

export interface VisionAnalyzePayload {
  prompt?: string;
  mode?: VisionMode;
  image_base64?: string | null;
  allow_cloud?: boolean;
  save_screenshot?: boolean;
}

export interface VisionAnalysisResponse {
  analysis_id: string;
  timestamp: string;
  mode: VisionMode;
  source: string;
  capture_engine: string;
  ocr_engine: string;
  ocr_text: string;
  ocr_confidence: number;
  observations: string[];
  detected_errors: DetectedErrorObservation[];
  summary: string;
  disclaimer: string;
  used_cloud: boolean;
  screenshot_saved: boolean;
  model_used: string | null;
  warning: string | null;
}

export type PluginStatus =
  | "disabled"
  | "validated"
  | "tested"
  | "accepted"
  | "enabled"
  | "rejected"
  | "tampered";

export interface PluginFilesystemPermissions {
  read: string[];
  write: string[];
}

export interface PluginPermissions {
  filesystem: PluginFilesystemPermissions;
  network: boolean;
  admin: boolean;
  /** Fixed backend functions a built-in plugin may ask for. */
  host_services?: string[];
}

export interface PluginArgSchema {
  type?: "string" | "integer" | "number" | "boolean";
  description?: string;
  default?: unknown;
  enum?: string[];
  minimum?: number;
  maximum?: number;
}

export type PluginCategory = "dev" | "system" | "productivity" | "hobby" | "network";

export interface PluginConfigField {
  name: string;
  title: string;
  type: "string" | "integer" | "boolean" | "array";
  minimum?: number | null;
  maximum?: number | null;
  options?: string[] | null;
}

export interface PluginConfig {
  values: Record<string, unknown>;
  fields: PluginConfigField[];
}

/** R0/R1 tools answer at once; anything that needs consent comes back as an ordinary task. */
export type PluginRunResponse = { result: Record<string, unknown> } | { task: TaskRecord };

export interface PluginToolSummary {
  name: string;
  title?: string;
  description: string;
  short_description?: string;
  risk_level?: RiskLevel | null;
  registered_name?: string;
  examples?: string[];
  args_schema?: { properties?: Record<string, PluginArgSchema>; required?: string[] };
}

export interface PluginValidationIssue {
  code: string;
  severity: string;
  message: string;
  location?: string | null;
}

export interface PluginValidationReport {
  passed: boolean;
  sha256: string;
  checked_at?: string;
  issues: PluginValidationIssue[];
}

export interface PluginTestCheck {
  name: string;
  passed: boolean;
  details: string;
  duration_ms?: number;
}

export interface PluginTestReport {
  passed: boolean;
  sha256: string;
  duration_ms: number;
  ran_at?: string;
  checks: PluginTestCheck[];
}

export interface PluginRecord {
  id: string;
  schema_version: string;
  name: string;
  version: string;
  description: string;
  author: string;
  entrypoint: string;
  capabilities: string[];
  permissions: PluginPermissions;
  risk_level: RiskLevel;
  tools: PluginToolSummary[];
  status: PluginStatus;
  sha256: string;
  accepted: boolean;
  enabled: boolean;
  accepted_sha256?: string | null;
  accepted_at?: string | null;
  validation?: PluginValidationReport | null;
  test_report?: PluginTestReport | null;
  registered_tools?: string[];
  last_error?: string | null;
  category?: PluginCategory | null;
  icon?: string | null;
  has_config?: boolean;
}

export interface PluginListResponse {
  plugins: PluginRecord[];
  isolation_notice: string;
}

export type PluginCandidateStatus =
  | "ready_for_approval"
  | "installed"
  | "rejected"
  | "failed";

export interface PluginRepairAttempt {
  attempt: number;
  ast_valid: boolean;
  ast_issues: string[];
  tests_passed: boolean;
  returncode: number | null;
  traceback_excerpt: string;
  duration_ms: number;
}

export interface PluginCandidate {
  candidate_id: string;
  plugin_id: string;
  name: string;
  version: string;
  manifest_version: string;
  description: string;
  risk_level: string;
  status: PluginCandidateStatus;
  enabled: boolean;
  ast_passed: boolean;
  tests_passed: boolean;
  attempts_used: number;
  max_attempts: number;
  code_preview: string;
  test_code_preview: string;
  manifest: Record<string, unknown>;
  attempts: PluginRepairAttempt[];
  created_at: string;
  error?: string | null;
}

export interface PluginCandidateListResponse {
  candidates: PluginCandidate[];
  total: number;
}

export interface PluginFactoryGeneratePayload {
  goal: string;
  plugin_name?: string;
}

export interface PluginCandidateInstallResponse {
  candidate: PluginCandidate;
  installed: boolean;
  plugin_id: string;
}

export interface PluginCandidateRejectResponse {
  candidate_id: string;
  status: "rejected";
}

/** Fixed list of the shell; no other key can be taken away from Windows. */
export type GlobalShortcut =
  | "Ctrl+Shift+M" | "Ctrl+Alt+M" | "Ctrl+Alt+N" | "Ctrl+Alt+E" | "Ctrl+Alt+G" | "Ctrl+Alt+Q" | "Ctrl+Shift+E" | "Ctrl+Alt+F8" | "F8"
  | "disabled";

/** One mute for Windows and AETHER. Without `hardware` only AETHER's own listening could be switched. */
export interface MicrophoneState {
  muted: boolean;
  hardware: boolean;
  device: string | null;
  message: string;
  note: string | null;
}

export interface CustomPromptResponse {
  instructions: string;
  max_length: number;
  file_path: string;
  file_exists: boolean;
  file_chars: number;
  file_problem: string | null;
  preview: string;
}

export interface WatcherConfig {
  resources: boolean;
  cpu_percent: number;
  cpu_seconds: number;
  ram_percent: number;
  gpu_temperature_c: number;
  disk_free_gb: number;
  breaks: boolean;
  break_minutes: number;
}

export interface WatchersResponse {
  config: WatcherConfig;
  processes: Array<{ id: string; name: string; seconds: number }>;
}

export interface SceneShortcut {
  scenes: Scene[];
  shortcut_scene: string | null;
}

export interface QuickContextResult {
  kind: "error" | "code" | "foreign" | "text";
  title: string;
  detail: string;
  /** The beginning of the text with masked secrets. */
  preview: string;
  char_count: number;
  /** A Gemini key is saved, so the AI actions can be used. */
  ai_ready: boolean;
}

/** Newest release on GitHub; `latest` is `null` when there is none yet. */
export interface UpdateCheckResult {
  current: string;
  latest: string | null;
  update_available: boolean;
  download_url: string | null;
  /** The link leads straight to an installer, not to the page of the release. */
  installer: boolean;
}

export type CommandBarShortcut = "Alt+P" | "Ctrl+Alt+P" | "Ctrl+Alt+A" | "Ctrl+Alt+Space" | "disabled";

export interface AIUsageResponse {
  requests: number;
  failed_requests: number;
  prompt_tokens: number;
  output_tokens: number;
  total_tokens: number;
}

export interface ExtractedDocument {
  document_id: string;
  filename: string;
  char_count: number;
  truncated: boolean;
  secrets_masked: boolean;
  preview: string;
  kind?: "text" | "code" | "image";
  width?: number;
  height?: number;
}

export type DocumentAction =
  | "summarize"
  | "explain"
  | "key_points"
  | "find_bugs"
  | "simplify"
  | "question";

export interface DocumentAnswer {
  document_id: string;
  filename: string;
  answer: string;
  model: string;
  truncated: boolean;
}

/** Side of the main window where the Orb has its column. */
export type OrbPanelSide = "right" | "left";

export interface DesktopSettings {
  autostart_enabled: boolean;
  clipboard_quick_actions_enabled: boolean;
  clipboard_history_enabled?: boolean;
  floating_orb_always_on_top: boolean;
  minimize_to_tray: boolean;
  command_bar_shortcut?: CommandBarShortcut;
  mic_shortcut?: GlobalShortcut;
  scene_shortcut?: GlobalShortcut;
  context_shortcut?: GlobalShortcut;
  theme?: ThemeId;
  accent?: AccentId;
  orb_widget_enabled?: boolean;
  orb_context_bars_enabled?: boolean;
  orb_live_captions_enabled?: boolean;
  orb_skin?: OrbSkin;
  orb_eye_style?: OrbEyeStyle;
  orb_eyes_enabled?: boolean;
  ui_sounds_enabled?: boolean;
  auto_dnd_fullscreen?: boolean;
  orb_panel_side?: OrbPanelSide;
  /** Approvals of clipboard actions are logged without any part of the text. */
  clipboard_private_log?: boolean;
}

export type ThemeId = "obsidian-glass" | "obsidian-matte";

/** "theme" keeps the accent that belongs to the theme. */
export type AccentId = "theme" | "violet" | "ice" | "emerald" | "graphite";

export interface DesktopSettingsUpdatePayload {
  autostart_enabled?: boolean;
  clipboard_quick_actions_enabled?: boolean;
  clipboard_history_enabled?: boolean;
  floating_orb_always_on_top?: boolean;
  minimize_to_tray?: boolean;
  command_bar_shortcut?: CommandBarShortcut;
  mic_shortcut?: GlobalShortcut;
  scene_shortcut?: GlobalShortcut;
  context_shortcut?: GlobalShortcut;
  theme?: ThemeId;
  accent?: AccentId;
  orb_widget_enabled?: boolean;
  orb_context_bars_enabled?: boolean;
  orb_live_captions_enabled?: boolean;
  orb_eyes_enabled?: boolean;
  ui_sounds_enabled?: boolean;
  auto_dnd_fullscreen?: boolean;
  orb_panel_side?: OrbPanelSide;
  clipboard_private_log?: boolean;
}

export interface KillSwitchResponse {
  triggered: boolean;
  orb_state: "idle";
  cancelled_tasks: string[];
  killed_sandbox_processes: number;
  aborted_browser_sessions: number;
  voice_stopped: boolean;
  camera_stopped: boolean;
  timestamp: string;
}

export type ClipboardActionType = "fix" | "shorten" | "translate" | "explain";

export interface ClipboardMonitorResponse {
  enabled: boolean;
  has_text: boolean;
  sequence_hash: string | null;
  char_count: number;
  preview: string | null;
}

export interface SystemMetrics {
  cpu_percent: number | null;
  ram_percent: number | null;
  ram_used_gb: number | null;
  ram_total_gb: number | null;
  backend_ram_mb: number | null;
}

/** Only one of these can hold the webcam at a time. */
export type CameraMode = "aether_space" | "hand_steering" | "cfop_trainer";

interface CameraFeatureStatus {
  running: boolean;
  active_mode: CameraMode | null;
  availability_reason: string | null;
  error: string | null;
  /** Set when starting this feature took the camera over from the other one. */
  notice: string | null;
  cameras: Array<{ index: number; name: string; available: boolean }>;
}

export type PreviewSize = "640x360" | "960x540" | "1280x720";
export type PreviewFps = 15 | 24 | 30;

export interface AetherSpaceSettings {
  camera_index: number;
  mirror: boolean;
  show_skeleton: boolean;
  preview_size: PreviewSize;
  preview_fps: PreviewFps;
}

export interface AetherSpaceStatus extends CameraFeatureStatus {
  settings: AetherSpaceSettings;
}

export interface TrackedHand {
  side: string;
  /** 21 MediaPipe points, normalized to the (unmirrored) picture. */
  landmarks: Array<[number, number]>;
  /** Thumb–index distance relative to the palm; null when the hand is a fist. */
  pinch: number | null;
  open_palm: boolean;
}

export interface AetherSpaceFrame {
  seq: number;
  width: number;
  height: number;
  jpeg: string | null;
  hands: TrackedHand[];
}

export interface AetherSpaceFrameResponse {
  running: boolean;
  error: string | null;
  frame: AetherSpaceFrame | null;
}

export type SteeringGesture =
  | "open_palm"
  | "pinch"
  | "swipe_left"
  | "swipe_right"
  | "thumbs_up"
  | "thumbs_down";

export type SteeringAction =
  | "none"
  | "show_orb"
  | "scroll"
  | "pause_resume_task"
  | "pause_listening"
  | "interrupt_speech"
  | "deny_approval";

export interface HandSteeringSettings {
  camera_index: number;
  sensitivity: number;
  smoothing: number;
  deadzone: number;
  cursor_enabled: boolean;
  bindings: Record<SteeringGesture, SteeringAction>;
}

export type HandSteeringSettingsUpdate = Partial<Omit<HandSteeringSettings, "bindings">> & {
  bindings?: Partial<Record<SteeringGesture, SteeringAction>>;
};

export interface HandSteeringStatus extends CameraFeatureStatus {
  settings: HandSteeringSettings;
  last_gesture: {
    gesture: SteeringGesture;
    confidence: number;
    action: SteeringAction;
    blocked_reason: string | null;
    timestamp: string;
  } | null;
  /** Grows by one with every gesture that asks for the Orb. */
  orb_requests: number;
}

export interface DndStatus {
  active: boolean;
  /** Switched on by hand. */
  manual: boolean;
  /** Window rule that keeps it on, in words. */
  rule: string | null;
}

export type NotificationKind = "system" | "timer" | "voice" | "security" | "focus" | "routine";

export interface NotificationItem {
  id: number | string;
  kind: NotificationKind;
  text: string;
  created_at: number;
  read: boolean;
}

export interface NotificationsResponse {
  items: NotificationItem[];
  unread: number;
  dnd: DndStatus;
}

export interface ContextRule {
  process: string;
  title: string;
  fullscreen: boolean;
  dnd: boolean;
  response_style: ResponseStyle | null;
}

export interface KnowledgeStatus {
  folders: Array<{ path: string; files: number; available: boolean }>;
  files: number;
  chunks: number;
  scanned_at: number | null;
  /** Notes of the Notes Quickpad plugin take part in searching. */
  notes: boolean;
  indexing: boolean;
  done: number;
  total: number;
  error: string | null;
}

export type SearchKind = "conversation" | "note" | "flashcard" | "clipboard" | "document";

export interface SearchResult {
  kind: SearchKind;
  id: string;
  title: string;
  detail: string;
  path?: string | null;
  line?: number;
}

export interface MediaInfo {
  available: boolean;
  title: string | null;
  artist: string | null;
  playing: boolean;
}

export interface OrbWidgetData {
  cpu_percent: number | null;
  ram_percent: number | null;
  media: MediaInfo;
  dnd: DndStatus;
}

export type MediaAction = "play_pause" | "next" | "previous";

export interface VoiceNote {
  state: "idle" | "recording" | "transcribing" | "ready" | "error";
  seconds: number;
  max_seconds: number;
  text: string;
  error: string | null;
}

export interface UsageStats {
  days: Array<{ day: string; requests: number; tokens: number; focus_minutes: number }>;
  top: Array<{ name: string; title?: string; uses: number }>;
}

export interface LocalAnswer {
  model: string;
  answer: string;
  seconds: number;
}

/** Number of items by kind, e.g. `{ notes: 3 }`. */
export type BackupCounts = Record<string, number>;

export type ExtensionCategory = "productivity" | "dev" | "hobby" | "ai_media" | "system";
export type ExtensionUIMode = "declarative" | "sandbox_html" | "builtin_lazy";
export type ExtensionRiskLevel = "R0" | "R1" | "R2" | "R3" | "R4";

export interface ExtensionCatalogItem {
  id: string;
  name: string;
  version: string;
  category: ExtensionCategory;
  description: string;
  min_aether_version: string;
  max_risk: ExtensionRiskLevel;
  permissions: string[];
  host_services: string[];
  python_deps: string[];
  python_deps_size_mb: number;
  ui_mode: ExtensionUIMode;
  entry_backend: string | null;
  entry_ui: string | null;
  heavy: boolean;
  heavy_label: string | null;
  sha256: string | null;
  size_bytes: number;
  package_file?: string | null;
  package_url?: string | null;
  installable: boolean;
  builtin_plugin_id?: string | null;
  external_bridge?: {
    kind: string;
    default_url?: string;
    external_path?: string;
    settings_tab?: string;
  } | null;
  source: string;
  /** More than 0 for the Ultra shelf; such an extension has to be unlocked before it can be installed. */
  xp_cost?: number;
  unlocked?: boolean;
  installed: boolean;
  installed_version: string | null;
  enabled: boolean;
  update_available: boolean;
  required_consent: "R2" | "R3" | "R4";
}

export interface ExtensionCatalogResponse {
  extensions: ExtensionCatalogItem[];
  total: number;
  offline_mode: boolean;
  source_errors: string[];
}

export interface InstalledExtensionRecord {
  id: string;
  name: string;
  description: string;
  category: ExtensionCategory;
  version: string;
  status: "enabled" | "disabled";
  enabled: boolean;
  installed_at: string;
  source: string;
  sha256: string;
  install_path: string;
  granted_permissions: string[];
  venv_path: string | null;
  error_message: string | null;
  ui_mode: ExtensionUIMode;
  max_risk: ExtensionRiskLevel;
  entry_backend: string | null;
  entry_ui: string | null;
  heavy: boolean;
  heavy_label: string | null;
  python_deps: string[];
  update_available: boolean;
  latest_version: string | null;
}

export interface InstalledExtensionsResponse {
  extensions: InstalledExtensionRecord[];
  total: number;
  enabled_count: number;
}

export interface ExtensionInstallPreview {
  extension_id: string;
  name: string;
  version: string;
  category: ExtensionCategory;
  description: string;
  max_risk: ExtensionRiskLevel;
  required_consent: "R2" | "R3";
  permissions: string[];
  host_services: string[];
  python_deps: string[];
  python_deps_size_mb: number;
  ui_mode: ExtensionUIMode;
  heavy: boolean;
  heavy_label: string | null;
  sha256: string;
  size_bytes: number;
  source: string;
  warnings: string[];
}

export interface ExtensionSourceRecord {
  id: string;
  name: string;
  kind: "local" | "https";
  url: string;
  enabled: boolean;
  builtin: boolean;
  created_at: string;
}

export interface ExtensionSandboxUIResponse {
  id: string;
  name: string;
  version: string;
  ui_mode: "sandbox_html";
  html: string;
}

export interface PageWatcherAlert {
  id: number;
  rule_id: number;
  title: string;
  variant: string;
  price: string;
  url: string;
  at: number;
}

