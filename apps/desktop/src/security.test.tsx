import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "./App";
import { ApiClientError, type AetherTransport } from "./services/apiClient";
import type {
  AIStatusResponse,
  DiagnosticsResponse,
  PermissionsStatusResponse,
  PluginListResponse,
  PluginRecord,
  StatusResponse,
  TaskRecord,
  VisionAnalysisResponse,
  VisionStatusResponse,
  VoiceStatusResponse,
} from "./types/system";

const BASE_STATUS: StatusResponse = {
  status: "online",
  orb_state: "idle",
  version: "1.0.0",
  host: "127.0.0.1",
  port: 8765,
  session_id: "sess-sec-1",
  uptime_seconds: 12.4,
  database: {
    db_path: "C:\\Users\\Test\\AppData\\Local\\AETHER\\data\\aether.db",
    exists: true,
    sqlite_version: "3.50.4",
    schema_version: 6,
    session_count: 1,
    event_count: 5,
    task_count: 1,
    message_count: 0,
  },
  recent_events: [],
};

const FULL_DIAGNOSTICS: DiagnosticsResponse = {
  collected_at: "2026-12-06T22:00:00Z",
  platform: { system: "Windows", release: "11", machine: "AMD64" },
  readiness: {
    core_backend: true,
    local_ai: true,
    voice_stt: false,
    voice_tts: false,
    vision_capture: false,
    vision_ocr: false,
  },
  plugins: {
    discovered: 2,
    enabled: 1,
  },
  database: BASE_STATUS.database,
  tools: [
    { name: "python", available: true, version: "3.13.2 (64bit)", path: "python.exe", details: null },
    { name: "ollama", available: true, version: "0.40.21", path: "ollama.exe", details: null },
    {
      name: "voice_microphone",
      available: false,
      version: null,
      path: null,
      details: "Brak wykrytego sterownika/mikrofonu",
    },
    {
      name: "voice_stt",
      available: false,
      version: null,
      path: null,
      details: "Biblioteka faster-whisper nie jest zainstalowana.",
    },
    {
      name: "voice_tts",
      available: false,
      version: null,
      path: null,
      details: "Dostępny fallback przeglądarkowy.",
    },
    {
      name: "vision_capture",
      available: false,
      version: null,
      path: null,
      details: "Środowisko headless (brak wyświetlacza).",
    },
    {
      name: "vision_ocr",
      available: false,
      version: null,
      path: null,
      details: "Silnik OCR nie jest zainstalowany.",
    },
    {
      name: "plugins",
      available: true,
      version: "1/2 aktywnych",
      path: null,
      details: "Wykryte rozszerzenia: 2, aktywne: 1.",
    },
  ],
};

const BASE_AI_STATUS: AIStatusResponse = {
  provider: "gemini",
  api_key_configured: false,
  storage_backend: "local_secret_file",
  base_url: "https://generativelanguage.googleapis.com",
  configured_model: "gemini-3.5-flash-lite",
  selected_model: "gemini-3.5-flash-lite",
  available_models: ["gemini-3.5-flash-lite", "gemini-2.5-pro"],
  provider_available: false,
  model_available: false,
  ready: false,
  status: "not_configured",
  status_message: "Podaj klucz API w Settings → AI / Gemini.",
  warning: null,
  capabilities: { streaming: true, local: false, requires_network: true },
};

const BASE_PERMISSIONS: PermissionsStatusResponse = {
  policy: {
    r0_auto_allow: true,
    r1_auto_allow: true,
    r2_requires_approval_or_trusted_session: true,
    r3_always_requires_approval: true,
    r4_blocked: true,
  },
  trusted_session: null,
  pending_approvals: [],
  recent_security_events: [],
};

const BASE_VOICE: VoiceStatusResponse = {
  state: "idle",
  session_active: false,
  session_id: null,
  microphone_active: false,
  speaking: false,
  conversation_mode: true,
  wake_word_enabled: false,
  audio_input_available: false,
  audio_output_available: false,
  stt_engine: { name: "faster-whisper", available: false, reason: "Brak biblioteki" },
  tts_engine: { name: "local-tts", available: false, reason: "Fallback przeglądarkowy" },
  settings: {
    voice_enabled: true,
    default_voice_id: "pl-PL-aether-neutral",
    speech_rate: 1.0,
    volume: 0.8,
    conversation_mode: true,
    push_to_talk_shortcut: "Ctrl+Shift+Space",
  },
  voices: [
    {
      id: "pl-PL-aether-neutral",
      name: "AETHER Polski",
      language: "pl-PL",
      engine: "local-tts",
      available: true,
    },
  ],
  last_transcript: null,
  last_spoken_text: null,
  last_error: null,
};

const BASE_VISION: VisionStatusResponse = {
  background_recording: false,
  cloud_upload_default: false,
  capture_available: false,
  capture_engine: "local-screen-capture",
  capture_reason: "Headless",
  ocr_available: false,
  ocr_engine: "local-ocr",
  ocr_reason: "Brak OCR",
  last_analysis_at: null,
  last_error: null,
};

const BASE_VISION_ANALYSIS: VisionAnalysisResponse = {
  analysis_id: "vis-sec-1",
  timestamp: "2026-12-06T22:00:00Z",
  mode: "general",
  source: "screen_capture",
  capture_engine: "local-screen-capture",
  ocr_engine: "local-ocr",
  ocr_text: "",
  ocr_confidence: 0,
  observations: ["Brak aktywnego wyświetlacza."],
  detected_errors: [],
  summary: "Analiza lokalna na żądanie.",
  disclaimer: "Wyniki są obserwacjami pomocniczymi.",
  used_cloud: false,
  screenshot_saved: false,
  model_used: null,
  warning: "Środowisko headless.",
};

const SAMPLE_PLUGIN: PluginRecord = {
  id: "text-utils",
  schema_version: "1.0",
  name: "Text Utils",
  version: "1.0.0",
  description: "Narzędzia tekstowe R0.",
  author: "AETHER",
  entrypoint: "plugin.py",
  capabilities: ["text_processing"],
  permissions: { filesystem: { read: [], write: [] }, network: false, admin: false },
  risk_level: "R0",
  tools: [{ name: "text_stats", description: "Statystyki tekstu", risk_level: "R0" }],
  status: "disabled",
  sha256: "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
  accepted: false,
  enabled: false,
};

const SAMPLE_PLUGINS: PluginListResponse = {
  plugins: [SAMPLE_PLUGIN],
  isolation_notice: "Izolowany proces potomny python -I.",
};

const COMPLETED_TASK: TaskRecord = {
  id: "task-sec-1",
  session_id: "sess-sec-1",
  command: "Uruchom diagnostykę systemu",
  title: "Diagnostyka systemu AETHER",
  task_type: "system_diagnostics",
  status: "completed",
  current_step_index: null,
  current_step: null,
  steps: [],
  progress: { completed_steps: 1, total_steps: 1 },
  created_at: "2026-12-06T22:00:00Z",
  started_at: "2026-12-06T22:00:00Z",
  completed_at: "2026-12-06T22:00:01Z",
  result: { summary: "Diagnostyka OK." },
  error: null,
};

function createSecurityTransport(overrides: Partial<AetherTransport> = {}): AetherTransport {
  return {
    getHealth: vi.fn().mockResolvedValue({ status: "ok", service: "aether-backend", version: "1.0.0" }),
    getStatus: vi.fn().mockResolvedValue(BASE_STATUS),
    getDiagnostics: vi.fn().mockResolvedValue(FULL_DIAGNOSTICS),
    createTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    getCurrentTask: vi.fn().mockResolvedValue(null),
    listTasks: vi.fn().mockResolvedValue([]),
    getTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    pauseTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    resumeTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    cancelTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    getAIStatus: vi.fn().mockResolvedValue(BASE_AI_STATUS),
    updateAIConfig: vi.fn().mockResolvedValue({
      ...BASE_AI_STATUS,
      api_key_configured: true,
      provider_available: true,
      model_available: true,
      ready: true,
      status: "ready",
    }),
    testAIConnection: vi.fn().mockResolvedValue({
      ok: true,
      provider: "gemini",
      model: "gemini-3.5-flash-lite",
      message: "OK",
      models: ["gemini-3.5-flash-lite"],
    }),
    getCurrentConversation: vi.fn().mockResolvedValue({
      conversation: { id: "default", title: "Rozmowa", created_at: "", updated_at: "" },
      messages: [],
    }),
    clearCurrentConversation: vi.fn().mockResolvedValue({
      conversation: { id: "default", title: "Rozmowa", created_at: "", updated_at: "" },
      messages: [],
    }),
    streamAIChat: vi.fn().mockResolvedValue(undefined),
    routeCommand: vi.fn().mockResolvedValue({ route: "task", reason: "diagnostics" }),
    listTools: vi.fn().mockResolvedValue([]),
    getPermissionsStatus: vi.fn().mockResolvedValue(BASE_PERMISSIONS),
    updatePermissionPolicy: vi.fn().mockResolvedValue(BASE_PERMISSIONS),
    decideApproval: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    startTrustedSession: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    revokeTrustedSession: vi.fn().mockResolvedValue(BASE_PERMISSIONS),
    listSecurityEvents: vi.fn().mockResolvedValue([]),
    listMemories: vi.fn().mockResolvedValue({
      entries: [],
      counts: { user: 0, project: 0, system: 0, tasks: 0 },
      matching_tasks: [],
    }),
    createMemory: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    updateMemory: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    deleteMemory: vi.fn().mockResolvedValue(undefined),
    clearMemoryCategory: vi.fn().mockResolvedValue({ category: "user", deleted_count: 0 }),
    refreshMemory: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    getSessionRecovery: vi.fn().mockResolvedValue({ recoverable_task: null, environment_check: null }),
    resumeRecoveredTask: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    dismissRecoveredTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    getVoiceStatus: vi.fn().mockResolvedValue(BASE_VOICE),
    updateVoiceSettings: vi.fn().mockResolvedValue(BASE_VOICE),
    startVoiceSession: vi.fn().mockResolvedValue({
      ...BASE_VOICE,
      state: "listening",
      session_active: true,
      session_id: "vs-sec",
    }),
    stopVoiceSession: vi.fn().mockResolvedValue(BASE_VOICE),
    interruptVoice: vi.fn().mockResolvedValue(BASE_VOICE),
    speakVoice: vi.fn().mockResolvedValue({
      spoken: true,
      interrupted: false,
      fallback_to_browser_tts: true,
      text: "Test",
      voice_id: "pl-PL-aether-neutral",
      speech_rate: 1.0,
      volume: 0.8,
      status: BASE_VOICE,
    }),
    submitVoiceUtterance: vi.fn().mockResolvedValue({
      transcript: "test",
      engine: "transcript",
      confidence: 1.0,
      status: BASE_VOICE,
    }),
    getVisionStatus: vi.fn().mockResolvedValue(BASE_VISION),
    analyzeVision: vi.fn().mockResolvedValue(BASE_VISION_ANALYSIS),
    listPlugins: vi.fn().mockResolvedValue(SAMPLE_PLUGINS),
    refreshPlugins: vi.fn().mockResolvedValue(SAMPLE_PLUGINS),
    validatePlugin: vi.fn().mockResolvedValue({
      ...SAMPLE_PLUGIN,
      status: "validated",
      validation: { passed: true, sha256: SAMPLE_PLUGIN.sha256, issues: [] },
    }),
    testPlugin: vi.fn().mockResolvedValue(SAMPLE_PLUGIN),
    acceptPlugin: vi.fn().mockResolvedValue(SAMPLE_PLUGIN),
    enablePlugin: vi.fn().mockResolvedValue(SAMPLE_PLUGIN),
    disablePlugin: vi.fn().mockResolvedValue(SAMPLE_PLUGIN),
    revokePlugin: vi.fn().mockResolvedValue(SAMPLE_PLUGIN),
    ...overrides,
  };
}

describe("AETHER 1.0 Frontend Security, Resilience, and Diagnostics Audit", () => {
  it("keeps localStorage and sessionStorage completely free of secrets across Gemini, Voice, Vision, and Plugin flows", async () => {
    window.localStorage.clear();
    window.sessionStorage.clear();

    const transport = createSecurityTransport();
    const { container } = render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    // Trigger Voice push-to-talk start & stop + Vision on-demand scan.
    fireEvent.click(screen.getByTestId("voice-ptt-btn"));
    await screen.findByTestId("voice-session-bar");
    fireEvent.click(screen.getByTestId("voice-stop-session-btn"));
    await waitFor(() => {
      expect(screen.queryByTestId("voice-session-bar")).not.toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId("composer-menu-btn"));
    fireEvent.click(screen.getByTestId("vision-analyze-btn"));
    await screen.findByTestId("vision-observation-card");

    // Go to Settings: save a dummy API key and validate a plugin.
    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-ai"));
    const keyInput = (await screen.findByTestId("gemini-api-key-input")) as HTMLInputElement;
    const dummySecret = "unit-test-ephemeral-secret-999";
    fireEvent.change(keyInput, { target: { value: dummySecret } });
    fireEvent.click(screen.getByTestId("gemini-save-key-btn"));

    await waitFor(() => {
      expect(transport.updateAIConfig).toHaveBeenCalledWith({ api_key: dummySecret });
    });

    expect(keyInput.value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Wtyczki" }));
    fireEvent.click(await screen.findByTestId("plugin-validate-btn-text-utils"));
    await waitFor(() => {
      expect(transport.validatePlugin).toHaveBeenCalledWith("text-utils");
    });

    // Strict browser storage & DOM leakage assertions.
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    expect(container.textContent).not.toContain(dummySecret);
  });

  it("keeps core Assistant HUD online and Settings responsive when optional Voice, Vision, and Plugin endpoints fail", async () => {
    const transport = createSecurityTransport({
      getVoiceStatus: vi.fn().mockRejectedValue(new ApiClientError("Voice unavailable", 503)),
      getVisionStatus: vi.fn().mockRejectedValue(new ApiClientError("Vision unavailable", 503)),
      listPlugins: vi.fn().mockRejectedValue(new ApiClientError("Plugins unavailable", 503)),
    });

    render(<App transport={transport} />);

    // Core backend must remain online & usable despite optional subsystem failures.
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    expect(input).not.toBeDisabled();
    fireEvent.change(input, { target: { value: "Uruchom diagnostykę systemu" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("main-task-tile")).toBeInTheDocument();
    });

    // Settings also loads cleanly without crashing or showing a fatal diagnostics error.
    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-diagnostics"));
    const diagCard = await screen.findByTestId("diagnostics-card");
    expect(diagCard).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("renders readable Polish diagnostic labels for Voice, Vision, and Plugin counts honestly in Settings", async () => {
    const transport = createSecurityTransport();
    render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-diagnostics"));
    const diagCard = await screen.findByTestId("diagnostics-card");

    expect(within(diagCard).getByTestId("diagnostics-plugins-summary")).toHaveTextContent(
      "Pluginy: 1/2 aktywnych"
    );
    expect(within(diagCard).getByTestId("diag-tool-voice_microphone")).toHaveTextContent(
      "Głos · Mikrofon"
    );
    expect(within(diagCard).getByTestId("diag-tool-voice_stt")).toHaveTextContent(
      "Głos · Rozpoznawanie mowy (STT)"
    );
    expect(within(diagCard).getByTestId("diag-tool-voice_tts")).toHaveTextContent(
      "Głos · Synteza mowy (TTS)"
    );
    expect(within(diagCard).getByTestId("diag-tool-vision_capture")).toHaveTextContent(
      "Vision · Przechwytywanie ekranu"
    );
    expect(within(diagCard).getByTestId("diag-tool-vision_ocr")).toHaveTextContent(
      "Vision · Silnik OCR"
    );
    expect(within(diagCard).getByTestId("diag-tool-plugins")).toHaveTextContent(
      "Pluginy / Rozszerzenia"
    );
    expect(within(diagCard).getByTestId("diag-tool-plugins")).toHaveTextContent("1/2 aktywnych");
  });
});
