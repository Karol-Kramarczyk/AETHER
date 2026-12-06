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
  RegisteredToolInfo,
  StatusResponse,
  TaskRecord,
  VisionAnalysisResponse,
  VisionStatusResponse,
  VoiceStatusResponse,
} from "./types/system";

const MOCK_STATUS: StatusResponse = {
  status: "online",
  orb_state: "idle",
  version: "0.1.0",
  host: "127.0.0.1",
  port: 8765,
  session_id: "sess-123",
  uptime_seconds: 1.5,
  database: {
    db_path: "C:\\Users\\Test\\AppData\\Local\\AETHER\\data\\aether.db",
    exists: true,
    sqlite_version: "3.50.4",
    schema_version: 3,
    session_count: 1,
    event_count: 2,
    task_count: 1,
    message_count: 0,
  },
  recent_events: [],
};

const MOCK_DIAGNOSTICS: DiagnosticsResponse = {
  collected_at: "2026-12-06T15:00:00Z",
  platform: { system: "Windows", release: "11", machine: "AMD64" },
  readiness: { core_backend: true, local_ai: false },
  database: MOCK_STATUS.database,
  tools: [
    { name: "python", available: true, version: "3.13.17 (64bit)", path: "python.exe", details: null },
    { name: "ollama", available: false, version: null, path: null, details: "Not installed" },
  ],
};

const MOCK_AI_OFFLINE: AIStatusResponse = {
  provider: "ollama",
  provider_available: false,
  base_url: "http://127.0.0.1:11434",
  configured_model: "qwen2.5:3b",
  model_available: false,
  ready: false,
  status_message: "Usługa Ollama nie jest uruchomiona lub nie jest zainstalowana na tym komputerze.",
  routing_warning: null,
  capabilities: { streaming: true, local: true, requires_network: false },
  cloud_enabled: false,
  installed_models: [],
  recommended_models: [
    {
      name: "qwen2.5:3b",
      license: "Qwen Research License (niekomercyjna)",
      approx_size: "~1.9 GB (Q4_K_M)",
      notes: "Zalecany",
    },
  ],
};

const MOCK_AI_READY: AIStatusResponse = {
  ...MOCK_AI_OFFLINE,
  provider_available: true,
  model_available: true,
  ready: true,
  status_message: "Lokalny model 'qwen2.5:3b' jest gotowy.",
  installed_models: [
    {
      name: "qwen2.5:3b",
      size_bytes: 1_900_000_000,
      parameter_size: "3B",
      quantization: "Q4_K_M",
      family: "qwen2",
    },
  ],
};

const RUNNING_TASK: TaskRecord = {
  id: "task-1",
  session_id: "sess-123",
  command: "Uruchom diagnostykę systemu",
  title: "Diagnostyka systemu AETHER",
  task_type: "system_diagnostics",
  status: "running",
  current_step_index: 1,
  current_step: {
    id: "step-2",
    task_id: "task-1",
    step_index: 1,
    title: "Zebranie diagnostyki środowiska lokalnego",
    description: "Wykrycie narzędzi",
    action_type: "environment_diagnostics",
    status: "running",
    result: null,
    error: null,
    started_at: "2026-12-06T16:00:01Z",
    completed_at: null,
  },
  steps: [
    {
      id: "step-1",
      task_id: "task-1",
      step_index: 0,
      title: "Kontrola dostępności backendu i bazy SQLite",
      description: "Check",
      action_type: "backend_health_check",
      status: "completed",
      result: { database_exists: true },
      error: null,
      started_at: "2026-12-06T16:00:00Z",
      completed_at: "2026-12-06T16:00:01Z",
    },
    {
      id: "step-2",
      task_id: "task-1",
      step_index: 1,
      title: "Zebranie diagnostyki środowiska lokalnego",
      description: "Wykrycie narzędzi",
      action_type: "environment_diagnostics",
      status: "running",
      result: null,
      error: null,
      started_at: "2026-12-06T16:00:01Z",
      completed_at: null,
    },
  ],
  progress: { completed_steps: 1, total_steps: 2 },
  created_at: "2026-12-06T16:00:00Z",
  started_at: "2026-12-06T16:00:00Z",
  completed_at: null,
  result: null,
  error: null,
};

const COMPLETED_TASK: TaskRecord = {
  ...RUNNING_TASK,
  status: "completed",
  current_step_index: null,
  current_step: null,
  steps: RUNNING_TASK.steps.map((s) => ({ ...s, status: "completed" })),
  progress: { completed_steps: 2, total_steps: 2 },
  completed_at: "2026-12-06T16:00:02Z",
  result: { summary: "Diagnostyka zakończona pomyślnie." },
};

const MOCK_PERMISSIONS: PermissionsStatusResponse = {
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

const MOCK_TOOLS: RegisteredToolInfo[] = [
  {
    name: "system.health_check",
    title: "Kontrola stanu backendu",
    description: "Sprawdza lokalny backend",
    risk_level: "R0",
    required_capabilities: ["read_system"],
    reversible: true,
    sends_data_externally: false,
    timeout_seconds: 5,
    available: true,
    availability_details: null,
  },
  {
    name: "notes.save",
    title: "Zapis notatki roboczej",
    description: "Zapisuje notatkę w workspace_notes",
    risk_level: "R2",
    required_capabilities: ["write_workspace_notes"],
    reversible: true,
    sends_data_externally: false,
    timeout_seconds: 5,
    available: true,
    availability_details: null,
  },
];

function makeTransport(overrides: Partial<AetherTransport> = {}): AetherTransport {
  return {
    getHealth: vi.fn().mockResolvedValue({ status: "ok", service: "aether-backend", version: "0.1.0" }),
    getStatus: vi.fn().mockResolvedValue(MOCK_STATUS),
    getDiagnostics: vi.fn().mockResolvedValue(MOCK_DIAGNOSTICS),
    createTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    getCurrentTask: vi.fn().mockResolvedValue(null),
    listTasks: vi.fn().mockResolvedValue([COMPLETED_TASK]),
    getTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    pauseTask: vi.fn().mockResolvedValue({
      ...RUNNING_TASK,
      status: "paused",
      paused_at: "2026-12-06T16:00:02Z",
    }),
    resumeTask: vi.fn().mockResolvedValue(RUNNING_TASK),
    cancelTask: vi.fn().mockResolvedValue({
      ...RUNNING_TASK,
      status: "cancelled",
      error: "Zadanie zostało zatrzymane przez użytkownika.",
    }),
    getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_OFFLINE),
    updateAIConfig: vi.fn().mockResolvedValue({ ...MOCK_AI_READY, configured_model: "qwen2.5:1.5b" }),
    getCloudAiConfig: vi.fn().mockResolvedValue({
      provider: "gemini",
      enabled: false,
      api_key_configured: false,
      storage_backend: "local_secret_file",
      selected_model: "gemini-2.5-flash",
      available_models: ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
      status: "disabled",
      warning: null,
    }),
    updateCloudAiConfig: vi.fn().mockResolvedValue(MOCK_AI_OFFLINE),
    testCloudAiConnection: vi.fn().mockResolvedValue({
      ok: true,
      provider: "gemini",
      model: "gemini-2.5-flash",
      message: "Połączenie z Google Gemini (gemini-2.5-flash) działa poprawnie.",
      models: ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
    }),
    getCurrentConversation: vi.fn().mockResolvedValue({
      conversation: { id: "default", title: "Rozmowa AETHER", created_at: "", updated_at: "" },
      messages: [],
    }),
    clearCurrentConversation: vi.fn().mockResolvedValue({
      conversation: { id: "default", title: "Rozmowa AETHER", created_at: "", updated_at: "" },
      messages: [],
    }),
    streamAIChat: vi.fn().mockResolvedValue(undefined),
    routeCommand: vi.fn().mockResolvedValue({ route: "task", reason: "test" }),
    listTools: vi.fn().mockResolvedValue(MOCK_TOOLS),
    getPermissionsStatus: vi.fn().mockResolvedValue(MOCK_PERMISSIONS),
    updatePermissionPolicy: vi.fn().mockResolvedValue({
      ...MOCK_PERMISSIONS,
      policy: { ...MOCK_PERMISSIONS.policy, r1_auto_allow: false },
    }),
    decideApproval: vi.fn().mockResolvedValue({
      id: "appr-1",
      task_id: "task-appr",
      step_id: "step-appr",
      tool_name: "notes.save",
      operation_summary: "Zapis notatki roboczej",
      target_resources: ["notatka.txt"],
      expected_effect: "Zapis pliku",
      risk_level: "R2",
      reversible: true,
      sends_data_externally: false,
      arguments: { filename: "notatka.txt", content: "plan" },
      status: "approved",
      decision_reason: null,
      created_at: "2026-12-06T18:00:00Z",
      decided_at: "2026-12-06T18:00:01Z",
      consumed_at: null,
    }),
    startTrustedSession: vi.fn().mockResolvedValue({
      id: "ts-1",
      scope_path: "C:\\Users\\Test\\workspace_notes",
      allowed_tools: ["notes.save"],
      created_at: "2026-12-06T18:00:00Z",
      expires_at: "2026-12-06T18:15:00Z",
      revoked_at: null,
      remaining_seconds: 900,
    }),
    revokeTrustedSession: vi.fn().mockResolvedValue(MOCK_PERMISSIONS),
    listSecurityEvents: vi.fn().mockResolvedValue([
      {
        id: 1,
        session_id: "sess-123",
        task_id: "task-1",
        step_id: "step-1",
        tool_name: "system.elevated_maintenance",
        risk_level: "R4",
        decision: "blocked_r4",
        reason: "Zablokowano operację R4.",
        created_at: "2026-12-06T18:00:00Z",
      },
    ]),
    listMemories: vi.fn().mockResolvedValue({
      entries: [],
      counts: { user: 0, project: 0, system: 0, tasks: 1 },
      matching_tasks: [COMPLETED_TASK],
    }),
    createMemory: vi.fn().mockResolvedValue({
      id: "mem-new",
      category: "user",
      key: "styl",
      title: "Styl",
      content: "Zwięźle",
      metadata: {},
      source: "user_explicit",
      confirmed: true,
      created_at: "2026-12-06T18:00:00Z",
      updated_at: "2026-12-06T18:00:00Z",
      verified_at: null,
      is_stale: false,
    }),
    updateMemory: vi.fn().mockResolvedValue({
      id: "mem-1",
      category: "user",
      key: "styl",
      title: "Styl zaktualizowany",
      content: "Bardzo zwięźle",
      metadata: {},
      source: "user_explicit",
      confirmed: true,
      created_at: "2026-12-06T18:00:00Z",
      updated_at: "2026-12-06T18:05:00Z",
      verified_at: null,
      is_stale: false,
    }),
    deleteMemory: vi.fn().mockResolvedValue(undefined),
    clearMemoryCategory: vi.fn().mockResolvedValue({ category: "user", deleted_count: 1 }),
    refreshMemory: vi.fn().mockResolvedValue({
      system: {
        id: "mem-sys",
        category: "system",
        key: "system:environment",
        title: "Środowisko",
        content: "Windows 11",
        metadata: {},
        source: "system_probe",
        confirmed: true,
        created_at: "2026-12-06T18:00:00Z",
        updated_at: "2026-12-06T18:00:00Z",
        verified_at: "2026-12-06T18:00:00Z",
        is_stale: false,
      },
      project: {
        id: "mem-proj",
        category: "project",
        key: "project:AETHER",
        title: "Projekt: AETHER",
        content: "Gałąź main",
        metadata: {},
        source: "project_probe",
        confirmed: true,
        created_at: "2026-12-06T18:00:00Z",
        updated_at: "2026-12-06T18:00:00Z",
        verified_at: "2026-12-06T18:00:00Z",
        is_stale: false,
      },
    }),
    getSessionRecovery: vi.fn().mockResolvedValue({
      recoverable_task: null,
      environment_check: null,
    }),
    resumeRecoveredTask: vi.fn().mockResolvedValue({
      task: RUNNING_TASK,
      environment_check: {
        ready_to_resume: true,
        workspace_dir: "C:\\workspace",
        workspace_exists: true,
        project_root: "C:\\AETHER",
        project_root_exists: true,
        git_branch: "main",
        git_dirty_files_count: 0,
        missing_prerequisite_files: [],
        unavailable_tools: [],
        warnings: [],
        checked_at: "2026-12-06T18:00:00Z",
      },
    }),
    dismissRecoveredTask: vi.fn().mockResolvedValue({
      ...RUNNING_TASK,
      status: "cancelled",
    }),
    getVoiceStatus: vi.fn().mockResolvedValue(MOCK_VOICE_IDLE),
    updateVoiceSettings: vi.fn().mockResolvedValue(MOCK_VOICE_IDLE),
    startVoiceSession: vi.fn().mockResolvedValue({
      ...MOCK_VOICE_IDLE,
      state: "listening",
      session_active: true,
      session_id: "vs-1",
      microphone_active: true,
    }),
    stopVoiceSession: vi.fn().mockResolvedValue(MOCK_VOICE_IDLE),
    interruptVoice: vi.fn().mockResolvedValue({
      ...MOCK_VOICE_IDLE,
      state: "listening",
      session_active: true,
      session_id: "vs-1",
      speaking: false,
    }),
    speakVoice: vi.fn().mockResolvedValue({
      spoken: true,
      interrupted: false,
      fallback_to_browser_tts: true,
      text: "Test",
      voice_id: "pl-PL-aether-neutral",
      speech_rate: 1.0,
      volume: 0.8,
      status: MOCK_VOICE_IDLE,
    }),
    submitVoiceUtterance: vi.fn().mockResolvedValue({
      transcript: "test",
      engine: "transcript",
      confidence: 1.0,
      status: MOCK_VOICE_IDLE,
    }),
    getVisionStatus: vi.fn().mockResolvedValue(MOCK_VISION_STATUS),
    analyzeVision: vi.fn().mockResolvedValue(MOCK_VISION_RESULT),
    listPlugins: vi.fn().mockResolvedValue(MOCK_PLUGINS_LIST),
    refreshPlugins: vi.fn().mockResolvedValue(MOCK_PLUGINS_LIST),
    validatePlugin: vi.fn().mockResolvedValue(MOCK_PLUGIN_DISABLED),
    testPlugin: vi.fn().mockResolvedValue(MOCK_PLUGIN_DISABLED),
    acceptPlugin: vi.fn().mockResolvedValue(MOCK_PLUGIN_DISABLED),
    enablePlugin: vi.fn().mockResolvedValue(MOCK_PLUGIN_DISABLED),
    disablePlugin: vi.fn().mockResolvedValue(MOCK_PLUGIN_DISABLED),
    revokePlugin: vi.fn().mockResolvedValue(MOCK_PLUGIN_DISABLED),
    ...overrides,
  };
}

const MOCK_PLUGIN_DISABLED: PluginRecord = {
  id: "text-utils",
  schema_version: "1.0",
  name: "Text Utils",
  version: "1.0.0",
  description: "Bezpieczne narzędzia tekstowe i formatowanie JSON (R0).",
  author: "AETHER",
  entrypoint: "plugin.py",
  capabilities: ["text_processing"],
  permissions: {
    filesystem: { read: [], write: [] },
    network: false,
    admin: false,
  },
  risk_level: "R0",
  tools: [
    {
      name: "text_stats",
      description: "Zlicza znaki, słowa i linie tekstu.",
      risk_level: "R0",
    },
    {
      name: "format_json",
      description: "Waliduje i formatuje tekst JSON.",
      risk_level: "R0",
    },
  ],
  status: "disabled",
  sha256: "a1b2c3d4e5f600112233445566778899a1b2c3d4e5f600112233445566778899",
  accepted: false,
  enabled: false,
  accepted_sha256: null,
  validation: null,
  test_report: null,
};

const MOCK_PLUGINS_LIST: PluginListResponse = {
  plugins: [MOCK_PLUGIN_DISABLED],
  isolation_notice:
    "Pluginy uruchamiane są w izolowanym procesie potomnym (python -I, bez tokenów sesyjnych, limit 5 s).",
};

const MOCK_VISION_STATUS: VisionStatusResponse = {
  background_recording: false,
  cloud_upload_default: false,
  capture_available: false,
  capture_engine: "local-screen-capture",
  capture_reason: "Brak aktywnego wyświetlacza (środowisko headless).",
  ocr_available: false,
  ocr_engine: "local-ocr",
  ocr_reason: "Biblioteka pytesseract nie jest zainstalowana.",
  last_analysis_at: null,
  last_error: null,
};

const MOCK_VISION_RESULT: VisionAnalysisResponse = {
  analysis_id: "vis-1",
  timestamp: "2026-12-06T20:20:00Z",
  mode: "general",
  source: "screen_capture",
  capture_engine: "mss",
  ocr_engine: "pytesseract",
  ocr_text: "Traceback (most recent call last):\nModuleNotFoundError: No module named 'httpx'",
  ocr_confidence: 0.92,
  observations: [
    "Na ekranie widoczny jest komunikat błędu Pythona (ModuleNotFoundError).",
    "Brakujący pakiet wskazany w komunikacie to 'httpx'.",
  ],
  detected_errors: [
    {
      kind: "Python ModuleNotFoundError",
      excerpt: "ModuleNotFoundError: No module named 'httpx'",
      possible_cause: "Pakiet 'httpx' nie jest zainstalowany w aktywnym środowisku Python.",
      suggested_steps: [
        "Sprawdź, czy aktywne jest środowisko .venv.",
        "Zainstaluj zależności projektu za zgodą użytkownika.",
      ],
    },
  ],
  summary: "Wykryto komunikat błędu Pythona wskazujący na brak modułu httpx.",
  disclaimer:
    "Wyniki analizy obrazu i OCR są obserwacjami pomocniczymi — zweryfikuj je przed podjęciem działań.",
  used_cloud: false,
  screenshot_saved: false,
  model_used: "qwen2.5:3b",
  warning: null,
};

const MOCK_VOICE_IDLE: VoiceStatusResponse = {
  state: "idle",
  session_active: false,
  session_id: null,
  microphone_active: false,
  speaking: false,
  conversation_mode: true,
  wake_word_enabled: false,
  audio_input_available: false,
  audio_output_available: false,
  stt_engine: {
    name: "faster-whisper",
    available: false,
    reason: "Biblioteka faster-whisper nie jest zainstalowana.",
  },
  tts_engine: {
    name: "local-tts",
    available: false,
    reason: "Brak lokalnego silnika TTS — dostępny fallback przeglądarkowy.",
  },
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
      name: "AETHER Polski (Neutralny)",
      language: "pl-PL",
      engine: "local-tts",
      available: true,
    },
    {
      id: "pl-PL-aether-calm",
      name: "AETHER Polski (Spokojny)",
      language: "pl-PL",
      engine: "local-tts",
      available: true,
    },
    {
      id: "en-US-aether-neutral",
      name: "AETHER English (Neutral)",
      language: "en-US",
      engine: "local-tts",
      available: true,
    },
  ],
  last_transcript: null,
  last_spoken_text: null,
  last_error: null,
};

describe("AETHER Stage 3 App", () => {
  it("submits deterministic diagnostics task even when Ollama is offline", async () => {
    const transport = makeTransport();
    render(<App transport={transport} pollIntervalMs={50} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Uruchom diagnostykę systemu" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("main-task-tile")).toBeInTheDocument();
    });
    expect(screen.getByTestId("task-status-badge")).toHaveTextContent("Zakończone");
  });

  it("streams local AI chat response when Ollama and model are ready", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
      routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "AI online" }),
      streamAIChat: vi.fn().mockImplementation(async (message, onEvent) => {
        onEvent({
          event: "meta",
          data: {
            conversation_id: "default",
            user_message: {
              id: "m1",
              conversation_id: "default",
              role: "user",
              content: message,
              model: null,
              created_at: "2026-12-06T17:00:00Z",
            },
            model: "qwen2.5:3b",
            fits_vram: true,
            warning: null,
          },
        });
        onEvent({ event: "token", data: { delta: "Cześć!", model: "qwen2.5:3b" } });
        onEvent({
          event: "done",
          data: {
            conversation_id: "default",
            assistant_message: {
              id: "m2",
              conversation_id: "default",
              role: "assistant",
              content: "Cześć!",
              model: "qwen2.5:3b",
              created_at: "2026-12-06T17:00:01Z",
            },
            model: "qwen2.5:3b",
            eval_count: 5,
          },
        });
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Cześć, kim jesteś?" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(transport.routeCommand).toHaveBeenCalledWith("Cześć, kim jesteś?");
      expect(screen.getByTestId("ai-conversation-card")).toBeInTheDocument();
      expect(screen.getByText("Cześć!")).toBeInTheDocument();
    });
  });

  it("aborts streaming cleanly and removes provisional message", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
      routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "AI online" }),
      streamAIChat: vi.fn().mockImplementation(
        (message, onEvent, signal?: AbortSignal) =>
          new Promise<void>((resolve) => {
            onEvent({
              event: "meta",
              data: {
                conversation_id: "default",
                user_message: {
                  id: "m-abort",
                  conversation_id: "default",
                  role: "user",
                  content: message,
                  model: null,
                  created_at: "2026-12-06T17:00:00Z",
                },
                model: "qwen2.5:3b",
                fits_vram: true,
                warning: null,
              },
            });
            onEvent({ event: "token", data: { delta: "Część odpowiedzi...", model: "qwen2.5:3b" } });
            signal?.addEventListener("abort", () => resolve(), { once: true });
          })
      ),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Opowiedz długą historię" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Zatrzymaj" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Zatrzymaj" }));

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText("Opowiedz długą historię")).not.toBeInTheDocument();
  });

  it("surfaces mid-stream AI error and rolls back provisional message", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
      routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "AI online" }),
      streamAIChat: vi.fn().mockImplementation(async (message, onEvent) => {
        onEvent({
          event: "meta",
          data: {
            conversation_id: "default",
            user_message: {
              id: "m-err",
              conversation_id: "default",
              role: "user",
              content: message,
              model: null,
              created_at: "2026-12-06T17:00:00Z",
            },
            model: "qwen2.5:3b",
            fits_vram: true,
            warning: null,
          },
        });
        onEvent({
          event: "error",
          data: { detail: "Lokalny model zwrócił pustą odpowiedź" },
        });
      }),
    });

    const { container } = render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Test błędu" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Lokalny model zwrócił pustą odpowiedź");
    });
    expect(container.querySelector("[data-orb-state='error']")).toBeInTheDocument();
    expect(screen.queryByText("Test błędu")).not.toBeInTheDocument();
  });

  it("allows updating configured local model in Settings view", async () => {
    const transport = makeTransport();
    render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    const modelInput = await screen.findByLabelText("Aktywny model lokalny");
    fireEvent.change(modelInput, { target: { value: "qwen2.5:1.5b" } });
    fireEvent.click(screen.getByRole("button", { name: "Zapisz model" }));

    await waitFor(() => {
      expect(transport.updateAIConfig).toHaveBeenCalledWith("qwen2.5:1.5b");
    });
  });

  it("shows error Orb state when backend is offline", async () => {
    const transport = makeTransport({
      getHealth: vi.fn().mockRejectedValue(new ApiClientError("Brak połączenia z lokalnym backendem AETHER.")),
    });

    const { container } = render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Brak połączenia z backendem");
    });
    expect(container.querySelector("[data-orb-state='error']")).toBeInTheDocument();
  });

  it("renders approval prompt inside main TaskTile and forwards user approval", async () => {
    const waitingTask: TaskRecord = {
      ...RUNNING_TASK,
      id: "task-appr",
      title: "Zapis notatki: notatka.txt",
      command: "Zapisz notatkę: plan",
      status: "waiting_for_approval",
      pending_approval: {
        id: "appr-1",
        task_id: "task-appr",
        step_id: "step-appr",
        tool_name: "notes.save",
        operation_summary: "Zapis notatki roboczej",
        target_resources: ["C:\\workspace_notes\\notatka.txt"],
        expected_effect: "Utworzenie pliku notatka.txt",
        risk_level: "R2",
        reversible: true,
        sends_data_externally: false,
        arguments: { filename: "notatka.txt", content: "plan" },
        status: "pending",
        decision_reason: null,
        created_at: "2026-12-06T18:00:00Z",
        decided_at: null,
        consumed_at: null,
      },
    };
    const transport = makeTransport({
      createTask: vi.fn().mockResolvedValue(waitingTask),
      getTask: vi.fn().mockResolvedValue({ ...COMPLETED_TASK, id: "task-appr", pending_approval: null }),
    });

    render(<App transport={transport} pollIntervalMs={500} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Zapisz notatkę: plan" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("approval-prompt")).toBeInTheDocument();
    });
    expect(screen.getByText(/Poziom R2/)).toBeInTheDocument();
    expect(screen.getByText(/Wyłącznie lokalnie/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Zatwierdź" }));

    await waitFor(() => {
      expect(transport.decideApproval).toHaveBeenCalledWith("appr-1", true);
    });
  });

  it("displays Tool Registry in Settings and security events in Activity", async () => {
    const transport = makeTransport();
    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    await waitFor(() => {
      expect(screen.getByTestId("tool-registry-card")).toBeInTheDocument();
      expect(screen.getByText("notes.save")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Activity" }));
    fireEvent.click(await screen.findByRole("button", { name: /Bezpieczeństwo i zgody/ }));
    await waitFor(() => {
      expect(screen.getByTestId("security-events-list")).toBeInTheDocument();
      expect(screen.getByText("Zablokowano operację R4.")).toBeInTheDocument();
    });
  });

  it("renders terminal stdout preview in TaskTile and starts Stage 5 trusted session in Settings", async () => {
    const terminalTask: TaskRecord = {
      ...COMPLETED_TASK,
      id: "task-term",
      title: "Terminal: git_status",
      command: "Sprawdź status Git",
      result: {
        summary: "Polecenie 'git status --short --branch' zakończone (kod 0): ## main",
        stdout: "## main...origin/main\n?? new_file.py",
      },
    };
    const transport = makeTransport({
      createTask: vi.fn().mockResolvedValue(terminalTask),
      getPermissionsStatus: vi.fn().mockResolvedValue({
        ...MOCK_PERMISSIONS,
        allowed_scopes: {
          read_roots: ["C:\\workspace", "C:\\repo"],
          write_roots: ["C:\\workspace"],
        },
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Sprawdź status Git" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("task-result-preview")).toHaveTextContent("## main...origin/main");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    const tsBtn = await screen.findByRole("button", { name: "Uruchom sesję zaufaną" });
    fireEvent.click(tsBtn);

    await waitFor(() => {
      expect(transport.startTrustedSession).toHaveBeenCalledWith(15, [
        "notes.save",
        "files.write",
        "terminal.run_allowed",
      ]);
    });
  });

  it("supports pausing and resuming a multi-step task on a single TaskTile and displays error reports", async () => {
    const pausedTask: TaskRecord = {
      ...RUNNING_TASK,
      id: "task-multi",
      title: "Raport projektu (raport.md)",
      status: "paused",
      paused_at: "2026-12-06T18:30:00Z",
      steps: [
        { ...RUNNING_TASK.steps[0], status: "completed" },
        { ...RUNNING_TASK.steps[1], status: "ready" },
      ],
    };
    const transport = makeTransport({
      createTask: vi.fn().mockResolvedValue({ ...RUNNING_TASK, id: "task-multi" }),
      getTask: vi.fn().mockResolvedValue({ ...RUNNING_TASK, id: "task-multi" }),
      pauseTask: vi.fn().mockResolvedValue(pausedTask),
      resumeTask: vi.fn().mockResolvedValue({ ...COMPLETED_TASK, id: "task-multi" }),
    });

    const { container } = render(<App transport={transport} pollIntervalMs={500} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Przygotuj raport projektu" } });
    fireEvent.submit(input.closest("form")!);

    const pauseBtn = await screen.findByTestId("pause-task-btn");
    fireEvent.click(pauseBtn);

    await waitFor(() => {
      expect(transport.pauseTask).toHaveBeenCalledWith("task-multi");
      expect(screen.getByTestId("task-status-badge")).toHaveTextContent("Wstrzymane");
      expect(container.querySelector("[data-orb-state='paused']")).toBeInTheDocument();
    });

    const resumeBtn = screen.getByTestId("resume-task-btn");
    fireEvent.click(resumeBtn);

    await waitFor(() => {
      expect(transport.resumeTask).toHaveBeenCalledWith("task-multi");
      expect(screen.getByTestId("task-status-badge")).toHaveTextContent("Zakończone");
    });
  });

  it("renders structured §18.4 error report in TaskTile on task failure", async () => {
    const failedTask: TaskRecord = {
      ...RUNNING_TASK,
      id: "task-fail",
      status: "failed",
      current_step_index: null,
      current_step: null,
      error: "Plik nie istnieje: 'brak.txt'.",
      error_report: {
        step_index: 0,
        step_title: "Odczyt pliku 'brak.txt'",
        tool_name: "files.read",
        action_type: "tool_invocation",
        error_excerpt: "Plik nie istnieje: 'brak.txt'.",
        repair_attempts: ["Wyszukanie pliku 'brak.txt' w katalogu projektu (R0)."],
        reverification_result: "Ponowna weryfikacja nieudana: brak dopasowań.",
        possible_causes: ["Zasób docelowy nie istnieje."],
        suggested_solutions: ["Sprawdź nazwę pliku."],
        system_state_changed: false,
      },
    };
    const transport = makeTransport({
      createTask: vi.fn().mockResolvedValue(failedTask),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Odczytaj plik: brak.txt" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("task-error-report")).toBeInTheDocument();
      expect(screen.getByTestId("task-error-report")).toHaveTextContent("Wykonane próby samonaprawy (1/1)");
      expect(screen.getByTestId("task-error-report")).toHaveTextContent("Stan systemu zmieniony: Nie");
    });
  });

  it("renders TaskTile in a HUD slot around the Orb with an SVG connector line", async () => {
    const transport = makeTransport({
      createTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Uruchom diagnostykę systemu" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("main-task-tile")).toBeInTheDocument();
      expect(screen.getByTestId("orb-task-connector")).toBeInTheDocument();
    });
    const stage = screen.getByTestId("orb-hud-stage");
    expect(["top-left", "top-right", "bottom-left", "bottom-right"]).toContain(
      stage.getAttribute("data-hud-slot")
    );
  });

  it("shows single startup session recovery prompt and resumes task on user click", async () => {
    const pausedTask: TaskRecord = {
      ...RUNNING_TASK,
      id: "task-rec",
      title: "Raport projektu (raport.md)",
      status: "paused",
      recovery_pending: true,
    };
    const transport = makeTransport({
      getCurrentTask: vi.fn().mockResolvedValue(pausedTask),
      getSessionRecovery: vi.fn().mockResolvedValue({
        recoverable_task: pausedTask,
        environment_check: {
          ready_to_resume: true,
          workspace_dir: "C:\\workspace",
          workspace_exists: true,
          project_root: "C:\\AETHER",
          project_root_exists: true,
          git_branch: "main",
          git_dirty_files_count: 1,
          missing_prerequisite_files: [],
          unavailable_tools: [],
          warnings: [],
          checked_at: "2026-12-06T19:00:00Z",
        },
      }),
      resumeRecoveredTask: vi.fn().mockResolvedValue({
        task: { ...COMPLETED_TASK, id: "task-rec" },
        environment_check: {
          ready_to_resume: true,
          workspace_dir: "C:\\workspace",
          workspace_exists: true,
          project_root: "C:\\AETHER",
          project_root_exists: true,
          git_branch: "main",
          git_dirty_files_count: 1,
          missing_prerequisite_files: [],
          unavailable_tools: [],
          warnings: [],
          checked_at: "2026-12-06T19:00:01Z",
        },
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("session-recovery-prompt")).toBeInTheDocument();
    });
    expect(screen.getByTestId("session-recovery-prompt")).toHaveTextContent("main");

    fireEvent.click(screen.getByTestId("recovery-resume-btn"));
    await waitFor(() => {
      expect(transport.resumeRecoveredTask).toHaveBeenCalledWith("task-rec");
      expect(screen.queryByTestId("session-recovery-prompt")).not.toBeInTheDocument();
    });
  });

  it("manages local memory (create, edit, delete, clear category) in Settings", async () => {
    const sampleEntry = {
      id: "mem-1",
      category: "user" as const,
      key: "styl",
      title: "Styl raportów",
      content: "Krótko i konkretnie",
      metadata: {},
      source: "user_explicit",
      confirmed: true,
      created_at: "2026-12-06T18:00:00Z",
      updated_at: "2026-12-06T18:00:00Z",
      verified_at: null,
      is_stale: false,
    };
    const transport = makeTransport({
      listMemories: vi.fn().mockResolvedValue({
        entries: [sampleEntry],
        counts: { user: 1, project: 0, system: 0, tasks: 1 },
        matching_tasks: [COMPLETED_TASK],
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    await waitFor(() => {
      expect(screen.getByTestId("memory-manager-card")).toBeInTheDocument();
      expect(screen.getByText("Styl raportów")).toBeInTheDocument();
    });

    // Add a new memory entry
    fireEvent.change(screen.getByLabelText("Klucz wpisu pamięci"), { target: { value: "jezyk" } });
    fireEvent.change(screen.getByLabelText("Tytuł wpisu pamięci"), { target: { value: "Język" } });
    fireEvent.change(screen.getByLabelText("Treść wpisu pamięci"), { target: { value: "Polski" } });
    fireEvent.click(screen.getByRole("button", { name: "Dodaj" }));

    await waitFor(() => {
      expect(transport.createMemory).toHaveBeenCalledWith({
        category: "user",
        key: "jezyk",
        title: "Język",
        content: "Polski",
      });
    });

    // Switch to user category tab and clear category
    fireEvent.click(screen.getByRole("button", { name: /Użytkownik \(1\)/ }));
    const clearBtn = await screen.findByTestId("clear-memory-category-btn");
    fireEvent.click(clearBtn);

    await waitFor(() => {
      expect(transport.clearMemoryCategory).toHaveBeenCalledWith("user");
    });
  });

  it("renders AI chat bubble inside OrbHudStage slot with a single #9275E8 SVG connector and no duplicate outside HUD", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
      routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "LLM chat" }),
      streamAIChat: vi.fn().mockImplementation(async (message, onEvent) => {
        onEvent({
          event: "meta",
          data: {
            conversation_id: "default",
            user_message: {
              id: "hud-m1",
              conversation_id: "default",
              role: "user",
              content: message,
              model: null,
              created_at: "2026-12-06T19:10:00Z",
            },
            model: "qwen2.5:3b",
            fits_vram: true,
            warning: null,
          },
        });
        onEvent({ event: "token", data: { delta: "Jestem lokalnym asystentem AETHER.", model: "qwen2.5:3b" } });
        onEvent({
          event: "done",
          data: {
            conversation_id: "default",
            assistant_message: {
              id: "hud-m2",
              conversation_id: "default",
              role: "assistant",
              content: "Jestem lokalnym asystentem AETHER.",
              model: "qwen2.5:3b",
              created_at: "2026-12-06T19:10:01Z",
            },
            model: "qwen2.5:3b",
            eval_count: 12,
          },
        });
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Kim jesteś?" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("ai-conversation-card")).toBeInTheDocument();
    });

    const stage = screen.getByTestId("orb-hud-stage");
    // Only one conversation card in the entire DOM, and it lives inside OrbHudStage.
    expect(screen.getAllByTestId("ai-conversation-card")).toHaveLength(1);
    expect(within(stage).getByTestId("ai-conversation-card")).toBeInTheDocument();
    expect(within(stage).getByTestId("orb-hud-chat-slot")).toBeInTheDocument();

    // Valid HUD slot and single #9275E8 SVG connector line attached to the Orb.
    const chatSlot = stage.getAttribute("data-chat-slot");
    expect(["top-left", "top-right", "bottom-left", "bottom-right"]).toContain(chatSlot);
    expect(stage.getAttribute("data-hud-slot")).toBe(chatSlot);

    const connector = within(stage).getByTestId("orb-chat-connector");
    expect(connector).toHaveAttribute("data-slot", chatSlot);
    const paths = connector.querySelectorAll("path");
    expect(paths).toHaveLength(1);
    expect(paths[0]).toHaveAttribute("stroke", "#9275E8");
    expect(within(stage).queryByTestId("orb-task-connector")).not.toBeInTheDocument();

    // Model & provider metadata + user/assistant content displayed cleanly inside HUD bubble.
    expect(within(stage).getByTestId("chat-model-label")).toHaveTextContent("qwen2.5:3b");
    expect(within(stage).getByText("Kim jesteś?")).toBeInTheDocument();
    expect(within(stage).getByText("Jestem lokalnym asystentem AETHER.")).toBeInTheDocument();

    // Dismissing hides the HUD bubble cleanly and exposes subtle reopen control.
    fireEvent.click(screen.getByTestId("dismiss-chat-btn"));
    expect(screen.queryByTestId("ai-conversation-card")).not.toBeInTheDocument();
    expect(screen.queryByTestId("orb-chat-connector")).not.toBeInTheDocument();
    expect(stage).toHaveAttribute("data-hud-slot", "idle");

    fireEvent.click(screen.getByTestId("reopen-chat-btn"));
    expect(within(stage).getByTestId("ai-conversation-card")).toBeInTheDocument();
    expect(within(stage).getByTestId("orb-chat-connector")).toBeInTheDocument();
  });

  it("switches cleanly between TaskTile and AI chat bubble inside OrbHudStage and supports full history toggle", async () => {
    const sixMessages = Array.from({ length: 6 }, (_, idx) => ({
      id: `hist-${idx + 1}`,
      conversation_id: "default",
      role: (idx % 2 === 0 ? "user" : "assistant") as "user" | "assistant",
      content: `Wiadomość numer ${idx + 1}`,
      model: idx % 2 === 1 ? "qwen2.5:3b" : null,
      created_at: `2026-12-06T19:00:0${idx}Z`,
    }));

    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
      getCurrentConversation: vi.fn().mockResolvedValue({
        conversation: { id: "default", title: "Rozmowa AETHER", created_at: "", updated_at: "" },
        messages: sixMessages,
      }),
      routeCommand: vi.fn().mockResolvedValue({ route: "task", reason: "diagnostics" }),
      createTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    });

    render(<App transport={transport} />);

    // Restored conversation opens inside OrbHudStage with latest 4 messages and full history toggle.
    await waitFor(() => {
      expect(screen.getByTestId("ai-conversation-card")).toBeInTheDocument();
    });
    const stage = screen.getByTestId("orb-hud-stage");
    expect(within(stage).getByTestId("orb-chat-connector")).toBeInTheDocument();
    expect(screen.queryByText("Wiadomość numer 1")).not.toBeInTheDocument();
    expect(screen.getByText("Wiadomość numer 6")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("chat-history-toggle"));
    expect(screen.getByText("Wiadomość numer 1")).toBeInTheDocument();

    // Running a task transitions the HUD stage cleanly from chat bubble to TaskTile.
    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Uruchom diagnostykę systemu" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(within(stage).getByTestId("main-task-tile")).toBeInTheDocument();
      expect(within(stage).getByTestId("orb-task-connector")).toBeInTheDocument();
    });
    expect(within(stage).queryByTestId("orb-chat-connector")).not.toBeInTheDocument();
    expect(screen.queryByTestId("ai-conversation-card")).not.toBeInTheDocument();

    // User can switch back to the saved conversation in HUD via reopen button.
    fireEvent.click(screen.getByTestId("reopen-chat-btn"));
    expect(within(stage).getByTestId("ai-conversation-card")).toBeInTheDocument();
    expect(within(stage).getByTestId("orb-chat-connector")).toBeInTheDocument();
    expect(within(stage).queryByTestId("orb-task-connector")).not.toBeInTheDocument();
  });

  it("defaults to local-first Ollama with cloud disabled and no cloud transmission indicator", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue({
        ...MOCK_AI_READY,
        active_provider: "ollama",
        cloud_active: false,
        cloud_notice: null,
        cloud: {
          provider: "gemini",
          enabled: false,
          api_key_configured: false,
          storage_backend: "local_secret_file",
          selected_model: "gemini-2.5-flash",
          available_models: ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
          status: "disabled",
          warning: null,
        },
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    // No cloud transmission badges on default local-first mode.
    expect(screen.queryByTestId("cloud-active-indicator")).not.toBeInTheDocument();
    expect(screen.queryByTestId("command-cloud-indicator")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    const cloudCard = await screen.findByTestId("cloud-ai-settings-card");
    expect(within(cloudCard).getByTestId("cloud-gemini-toggle")).toHaveAttribute("aria-checked", "false");
    expect(within(cloudCard).getByTestId("provider-select-gemini")).toBeDisabled();
    expect(within(cloudCard).getByTestId("cloud-key-status")).toHaveTextContent("Brak klucza");
    expect(within(cloudCard).getByTestId("cloud-privacy-notice")).toBeInTheDocument();
  });

  it("configures optional Gemini cloud provider, clears API key input after save without localStorage, and deletes key cleanly", async () => {
    window.localStorage.clear();

    let currentAiState: AIStatusResponse = {
      ...MOCK_AI_READY,
      active_provider: "ollama",
      cloud_active: false,
      cloud_notice: null,
      cloud: {
        provider: "gemini",
        enabled: false,
        api_key_configured: false,
        storage_backend: "local_secret_file",
        selected_model: "gemini-2.5-flash",
        available_models: ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
        status: "disabled",
        warning: null,
      },
    };

    const updateCloudAiConfig = vi.fn().mockImplementation(async (payload) => {
      const prevCloud = currentAiState.cloud!;
      const nextEnabled = payload.enabled !== undefined ? payload.enabled : prevCloud.enabled;
      const nextKeyConfigured = payload.clear_api_key
        ? false
        : payload.api_key
          ? true
          : prevCloud.api_key_configured;
      const nextModel = payload.model ?? prevCloud.selected_model;
      let nextActive = payload.active_provider ?? currentAiState.active_provider ?? "ollama";
      if (!nextEnabled || !nextKeyConfigured) {
        nextActive = "ollama";
      }
      const cloudActive = nextActive === "gemini";
      currentAiState = {
        ...currentAiState,
        cloud_enabled: nextEnabled,
        active_provider: nextActive,
        cloud_active: cloudActive,
        cloud_notice: cloudActive
          ? "Aktywny tryb chmury: zapytania trafiają do Google AI Studio (Gemini)."
          : null,
        cloud: {
          ...prevCloud,
          enabled: nextEnabled,
          api_key_configured: nextKeyConfigured,
          selected_model: nextModel,
          status: !nextEnabled ? "disabled" : nextKeyConfigured ? "ready" : "not_configured",
        },
      };
      return currentAiState;
    });

    const transport = makeTransport({
      getAIStatus: vi.fn().mockImplementation(async () => currentAiState),
      updateCloudAiConfig,
      testCloudAiConnection: vi.fn().mockResolvedValue({
        ok: true,
        provider: "gemini",
        model: "gemini-2.5-pro",
        message: "Połączenie z Google Gemini (gemini-2.5-pro) działa poprawnie.",
        models: ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    await screen.findByTestId("cloud-ai-settings-card");

    // 1. Enable Gemini cloud integration.
    fireEvent.click(screen.getByTestId("cloud-gemini-toggle"));
    await waitFor(() => {
      expect(updateCloudAiConfig).toHaveBeenCalledWith({ enabled: true });
      expect(screen.getByTestId("cloud-gemini-toggle")).toHaveAttribute("aria-checked", "true");
    });

    // 2. Save API key via password input and confirm input clears immediately & nothing touches localStorage.
    const keyInput = screen.getByTestId("cloud-api-key-input") as HTMLInputElement;
    expect(keyInput.type).toBe("password");
    expect(keyInput.getAttribute("autocomplete")).toBe("off");
    fireEvent.change(keyInput, { target: { value: "demo-secret-key-value" } });
    fireEvent.click(screen.getByTestId("cloud-save-key-btn"));

    await waitFor(() => {
      expect(updateCloudAiConfig).toHaveBeenCalledWith({ api_key: "demo-secret-key-value" });
      expect(screen.getByTestId("cloud-key-status")).toHaveTextContent("Klucz skonfigurowany");
    });
    expect(keyInput.value).toBe("");
    expect(window.localStorage.length).toBe(0);

    // 3. Select Gemini model.
    fireEvent.change(screen.getByTestId("cloud-gemini-model-select"), {
      target: { value: "gemini-2.5-pro" },
    });
    await waitFor(() => {
      expect(updateCloudAiConfig).toHaveBeenCalledWith({ model: "gemini-2.5-pro" });
    });

    // 4. Test connection.
    fireEvent.click(screen.getByTestId("cloud-test-connection-btn"));
    await waitFor(() => {
      expect(transport.testCloudAiConnection).toHaveBeenCalled();
      expect(screen.getByTestId("cloud-test-result")).toHaveTextContent("działa poprawnie");
    });

    // 5. Switch active provider to Gemini.
    fireEvent.click(screen.getByTestId("provider-select-gemini"));
    await waitFor(() => {
      expect(updateCloudAiConfig).toHaveBeenCalledWith({ active_provider: "gemini" });
      expect(screen.getByTestId("cloud-active-indicator")).toHaveTextContent("Chmura · Google Gemini");
    });

    // 6. Clear API key -> reverts back to local Ollama cleanly.
    fireEvent.click(screen.getByTestId("cloud-clear-key-btn"));
    await waitFor(() => {
      expect(updateCloudAiConfig).toHaveBeenCalledWith({ clear_api_key: true });
      expect(screen.getByTestId("cloud-key-status")).toHaveTextContent("Brak klucza");
      expect(screen.queryByTestId("cloud-active-indicator")).not.toBeInTheDocument();
    });
  });

  it("displays unmistakable cloud transmission badges in Assistant HUD and chat bubble when Gemini cloud is active", async () => {
    const geminiAiStatus: AIStatusResponse = {
      ...MOCK_AI_READY,
      provider: "gemini",
      configured_model: "gemini-2.5-flash",
      cloud_enabled: true,
      active_provider: "gemini",
      cloud_active: true,
      cloud_notice: "Dane zapytań są przesyłane poza komputer do Google AI Studio.",
      capabilities: { streaming: true, local: false, requires_network: true },
      cloud: {
        provider: "gemini",
        enabled: true,
        api_key_configured: true,
        storage_backend: "local_secret_file",
        selected_model: "gemini-2.5-flash",
        available_models: ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
        status: "ready",
        warning: null,
      },
    };

    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(geminiAiStatus),
      routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "Gemini chat" }),
      streamAIChat: vi.fn().mockImplementation(async (message, onEvent) => {
        onEvent({
          event: "meta",
          data: {
            conversation_id: "default",
            user_message: {
              id: "cloud-m1",
              conversation_id: "default",
              role: "user",
              content: message,
              model: null,
              created_at: "2026-12-06T20:00:00Z",
            },
            model: "gemini-2.5-flash",
            fits_vram: true,
            warning: null,
            provider: "gemini",
            is_cloud: true,
          },
        });
        onEvent({
          event: "token",
          data: {
            delta: "Odpowiedź z Gemini.",
            model: "gemini-2.5-flash",
            provider: "gemini",
            is_cloud: true,
          },
        });
        onEvent({
          event: "done",
          data: {
            conversation_id: "default",
            assistant_message: {
              id: "cloud-m2",
              conversation_id: "default",
              role: "assistant",
              content: "Odpowiedź z Gemini.",
              model: "gemini-2.5-flash",
              created_at: "2026-12-06T20:00:01Z",
              provider: "gemini",
              is_cloud: true,
            },
            model: "gemini-2.5-flash",
            eval_count: 8,
            provider: "gemini",
            is_cloud: true,
          },
        });
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    // Cloud indicators visible in header and command bar before sending prompt.
    expect(screen.getByTestId("cloud-active-indicator")).toHaveTextContent("Chmura · Google Gemini");
    expect(screen.getByTestId("command-cloud-indicator")).toHaveTextContent("Google AI Studio");

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Podsumuj architekturę" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("ai-conversation-card")).toBeInTheDocument();
    });

    const stage = screen.getByTestId("orb-hud-stage");
    const card = within(stage).getByTestId("ai-conversation-card");
    expect(card).toHaveAttribute("data-is-cloud", "true");
    expect(within(card).getByTestId("chat-cloud-badge")).toHaveTextContent("Chmura · Google Gemini");
    expect(within(card).getByText("Odpowiedź z Gemini.")).toBeInTheDocument();
    expect(within(stage).getByTestId("orb-chat-connector")).toBeInTheDocument();
  });

  it("keeps microphone OFF by default on load and does not auto-start voice session", async () => {
    const transport = makeTransport();
    const { container } = render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    expect(transport.startVoiceSession).not.toHaveBeenCalled();
    expect(screen.queryByTestId("voice-session-bar")).not.toBeInTheDocument();
    expect(screen.getByTestId("voice-ptt-btn")).toHaveAttribute("aria-pressed", "false");
    expect(container.querySelector("[data-orb-state='idle']")).toBeInTheDocument();
  });

  it("starts Conversation Mode via Push-to-Talk button & Ctrl+Shift+Space, speaks AI reply, interrupts, and stops session cleanly", async () => {
    const activeListeningVoice: VoiceStatusResponse = {
      ...MOCK_VOICE_IDLE,
      state: "listening",
      session_active: true,
      session_id: "vs-live-1",
      microphone_active: true,
    };

    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
      routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "Voice chat" }),
      startVoiceSession: vi.fn().mockResolvedValue(activeListeningVoice),
      stopVoiceSession: vi.fn().mockResolvedValue(MOCK_VOICE_IDLE),
      interruptVoice: vi.fn().mockResolvedValue(activeListeningVoice),
      speakVoice: vi.fn().mockResolvedValue({
        spoken: true,
        interrupted: false,
        fallback_to_browser_tts: true,
        text: "Odpowiadam głosowo.",
        voice_id: "pl-PL-aether-neutral",
        speech_rate: 1.0,
        volume: 0.8,
        status: activeListeningVoice,
      }),
      streamAIChat: vi.fn().mockImplementation(async (message, onEvent) => {
        onEvent({
          event: "meta",
          data: {
            conversation_id: "default",
            user_message: {
              id: "vm-1",
              conversation_id: "default",
              role: "user",
              content: message,
              model: null,
              created_at: "2026-12-06T20:10:00Z",
            },
            model: "qwen2.5:3b",
            fits_vram: true,
            warning: null,
          },
        });
        onEvent({
          event: "done",
          data: {
            conversation_id: "default",
            assistant_message: {
              id: "vm-2",
              conversation_id: "default",
              role: "assistant",
              content: "Odpowiadam głosowo.",
              model: "qwen2.5:3b",
              created_at: "2026-12-06T20:10:01Z",
            },
            model: "qwen2.5:3b",
            eval_count: 6,
          },
        });
      }),
    });

    const { container } = render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    // 1. Start voice session via Push-to-Talk button -> Orb enters listening state.
    fireEvent.click(screen.getByTestId("voice-ptt-btn"));
    await waitFor(() => {
      expect(transport.startVoiceSession).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId("voice-session-bar")).toBeInTheDocument();
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Nasłuchuję · Tryb rozmowy");
    });
    expect(container.querySelector("[data-orb-state='listening']")).toBeInTheDocument();
    expect(screen.getByTestId("voice-fallback-notice")).toBeInTheDocument();

    // 2. Completing an AI reply during active voice session invokes speakVoice and stays listening.
    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Powiedz cześć" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(transport.speakVoice).toHaveBeenCalledWith({ text: "Odpowiadam głosowo." });
    });
    expect(screen.getByTestId("voice-session-bar")).toBeInTheDocument();

    // 3. Interrupt button calls interruptVoice.
    fireEvent.click(screen.getByTestId("voice-interrupt-btn"));
    await waitFor(() => {
      expect(transport.interruptVoice).toHaveBeenCalledTimes(1);
    });

    // 4. Stop session button ends session and returns Orb to idle.
    fireEvent.click(screen.getByTestId("voice-stop-session-btn"));
    await waitFor(() => {
      expect(transport.stopVoiceSession).toHaveBeenCalledTimes(1);
      expect(screen.queryByTestId("voice-session-bar")).not.toBeInTheDocument();
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    // 5. Global Ctrl+Shift+Space shortcut starts voice session cleanly.
    fireEvent.keyDown(window, { ctrlKey: true, shiftKey: true, code: "Space", key: " " });
    await waitFor(() => {
      expect(transport.startVoiceSession).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId("voice-session-bar")).toBeInTheDocument();
    });
  });

  it("updates voice settings (voice profile, speech rate, volume, conversation mode) and tests/interrupts speech in Settings", async () => {
    let voiceState: VoiceStatusResponse = { ...MOCK_VOICE_IDLE };

    const updateVoiceSettings = vi.fn().mockImplementation(async (payload) => {
      voiceState = {
        ...voiceState,
        conversation_mode:
          payload.conversation_mode !== undefined
            ? payload.conversation_mode
            : voiceState.conversation_mode,
        settings: {
          ...voiceState.settings,
          ...payload,
        },
      };
      return voiceState;
    });

    const transport = makeTransport({
      getVoiceStatus: vi.fn().mockImplementation(async () => voiceState),
      updateVoiceSettings,
      speakVoice: vi.fn().mockImplementation(async (payload) => ({
        spoken: true,
        interrupted: false,
        fallback_to_browser_tts: true,
        text: payload.text,
        voice_id: voiceState.settings.default_voice_id,
        speech_rate: voiceState.settings.speech_rate,
        volume: voiceState.settings.volume,
        status: voiceState,
      })),
      interruptVoice: vi.fn().mockImplementation(async () => voiceState),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    const voiceCard = await screen.findByTestId("voice-settings-card");

    // Honest diagnostics badges shown for Audio Input, STT, TTS.
    expect(within(voiceCard).getByTestId("voice-diag-audio-input")).toHaveTextContent("Brak urządzenia");
    expect(within(voiceCard).getByTestId("voice-diag-stt")).toHaveTextContent("Niedostępny");
    expect(within(voiceCard).getByTestId("voice-diag-tts")).toHaveTextContent("Tryb fallback");

    // Shortcut is ignored when focused inside a password input (API key field).
    const passwordInput = screen.getByTestId("cloud-api-key-input");
    passwordInput.focus();
    fireEvent.keyDown(passwordInput, { ctrlKey: true, shiftKey: true, code: "Space", key: " " });
    expect(transport.startVoiceSession).not.toHaveBeenCalled();

    // Change default voice.
    fireEvent.change(within(voiceCard).getByTestId("voice-default-select"), {
      target: { value: "pl-PL-aether-calm" },
    });
    await waitFor(() => {
      expect(updateVoiceSettings).toHaveBeenCalledWith({ default_voice_id: "pl-PL-aether-calm" });
    });

    // Adjust speech rate slider.
    fireEvent.change(within(voiceCard).getByTestId("voice-rate-slider"), {
      target: { value: "1.3" },
    });
    await waitFor(() => {
      expect(updateVoiceSettings).toHaveBeenCalledWith({ speech_rate: 1.3 });
    });

    // Adjust volume slider (65% -> 0.65).
    fireEvent.change(within(voiceCard).getByTestId("voice-volume-slider"), {
      target: { value: "65" },
    });
    await waitFor(() => {
      expect(updateVoiceSettings).toHaveBeenCalledWith({ volume: 0.65 });
    });

    // Toggle Conversation Mode.
    fireEvent.click(within(voiceCard).getByTestId("voice-conversation-mode-toggle"));
    await waitFor(() => {
      expect(updateVoiceSettings).toHaveBeenCalledWith({ conversation_mode: false });
    });

    // Test voice speak & interrupt.
    fireEvent.click(within(voiceCard).getByTestId("voice-test-speak-btn"));
    await waitFor(() => {
      expect(transport.speakVoice).toHaveBeenCalled();
      expect(within(voiceCard).getByTestId("voice-feedback-banner")).toHaveTextContent("pl-PL-aether-calm");
    });

    fireEvent.click(within(voiceCard).getByTestId("voice-settings-interrupt-btn"));
    await waitFor(() => {
      expect(transport.interruptVoice).toHaveBeenCalled();
    });
  });

  it("triggers Vision strictly on demand with allow_cloud=false and save_screenshot=false, rendering observations, errors, OCR preview, and privacy badges", async () => {
    const transport = makeTransport();
    render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    // Vision MUST NEVER run automatically on startup.
    expect(transport.analyzeVision).not.toHaveBeenCalled();
    expect(screen.queryByTestId("vision-observation-card")).not.toBeInTheDocument();

    // User explicitly clicks "Analizuj ekran".
    fireEvent.click(screen.getByTestId("vision-analyze-btn"));

    const visionCard = await screen.findByTestId("vision-observation-card");
    expect(transport.analyzeVision).toHaveBeenCalledWith({
      mode: "general",
      image_base64: null,
      allow_cloud: false,
      save_screenshot: false,
    });

    // Privacy badges: on-demand, no background recording, local processing.
    const privacyBadges = within(visionCard).getByTestId("vision-privacy-badges");
    expect(privacyBadges).toHaveTextContent("Na żądanie");
    expect(privacyBadges).toHaveTextContent("Bez nagrywania w tle");
    expect(within(visionCard).getByTestId("vision-local-badge")).toHaveTextContent("Lokalnie");
    expect(within(visionCard).queryByTestId("vision-cloud-badge")).not.toBeInTheDocument();

    // Observations, detected error explanation, and mandatory disclaimer.
    expect(within(visionCard).getByTestId("vision-observations-list")).toHaveTextContent(
      "ModuleNotFoundError"
    );
    expect(within(visionCard).getByTestId("vision-detected-errors")).toHaveTextContent(
      "Pakiet 'httpx' nie jest zainstalowany"
    );
    expect(within(visionCard).getByTestId("vision-disclaimer")).toHaveTextContent(
      "obserwacjami pomocniczymi"
    );

    // Expandable OCR text preview.
    expect(within(visionCard).queryByTestId("vision-ocr-preview")).not.toBeInTheDocument();
    fireEvent.click(within(visionCard).getByTestId("vision-ocr-toggle"));
    expect(within(visionCard).getByTestId("vision-ocr-preview")).toHaveTextContent(
      "No module named 'httpx'"
    );

    // Quick re-run mode switch ("Wyjaśnij błąd").
    fireEvent.click(within(visionCard).getByTestId("vision-mode-explain_error"));
    await waitFor(() => {
      expect(transport.analyzeVision).toHaveBeenLastCalledWith({
        mode: "explain_error",
        image_base64: null,
        allow_cloud: false,
        save_screenshot: false,
      });
    });

    // Dismiss button hides card cleanly.
    fireEvent.click(within(visionCard).getByTestId("vision-dismiss-btn"));
    expect(screen.queryByTestId("vision-observation-card")).not.toBeInTheDocument();
  });

  it("displays honest Vision capture/OCR diagnostics and privacy guarantees in Settings", async () => {
    const transport = makeTransport();
    render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    const visionSettingsCard = await screen.findByTestId("vision-settings-card");

    expect(within(visionSettingsCard).getByTestId("vision-diag-capture")).toHaveTextContent(
      "Niedostępny"
    );
    expect(within(visionSettingsCard).getByTestId("vision-diag-ocr")).toHaveTextContent(
      "Niedostępny"
    );

    const guarantees = within(visionSettingsCard).getByTestId("vision-privacy-guarantees");
    expect(guarantees).toHaveTextContent("Wyłączone (na stałe)");
    expect(guarantees).toHaveTextContent("Wyłączona");
    expect(guarantees).toHaveTextContent("Wyłączone domyślnie");
  });

  it("enforces step-by-step plugin lifecycle (validate -> test -> accept -> enable -> disable -> revoke) in Settings", async () => {
    const sha = MOCK_PLUGIN_DISABLED.sha256;
    const validatedPlugin: PluginRecord = {
      ...MOCK_PLUGIN_DISABLED,
      status: "validated",
      validation: { passed: true, sha256: sha, issues: [] },
    };
    const testedPlugin: PluginRecord = {
      ...validatedPlugin,
      status: "tested",
      test_report: {
        passed: true,
        sha256: sha,
        duration_ms: 42,
        checks: [
          { name: "smoke_text_stats", passed: true, details: "Zwrócono poprawne statystyki" },
          { name: "env_isolation", passed: true, details: "Brak tokenów sesyjnych w procesie" },
        ],
      },
    };
    const acceptedPlugin: PluginRecord = {
      ...testedPlugin,
      status: "accepted",
      accepted: true,
      accepted_sha256: sha,
    };
    const enabledPlugin: PluginRecord = {
      ...acceptedPlugin,
      status: "enabled",
      enabled: true,
      registered_tools: ["plugin.text-utils.text_stats", "plugin.text-utils.format_json"],
    };
    const disabledPlugin: PluginRecord = {
      ...acceptedPlugin,
      status: "accepted",
      enabled: false,
      registered_tools: [],
    };
    const revokedPlugin: PluginRecord = {
      ...MOCK_PLUGIN_DISABLED,
      status: "disabled",
      accepted: false,
      enabled: false,
      validation: null,
      test_report: null,
    };

    const transport = makeTransport({
      listPlugins: vi.fn().mockResolvedValue(MOCK_PLUGINS_LIST),
      validatePlugin: vi.fn().mockResolvedValue(validatedPlugin),
      testPlugin: vi.fn().mockResolvedValue(testedPlugin),
      acceptPlugin: vi.fn().mockResolvedValue(acceptedPlugin),
      enablePlugin: vi.fn().mockResolvedValue(enabledPlugin),
      disablePlugin: vi.fn().mockResolvedValue(disabledPlugin),
      revokePlugin: vi.fn().mockResolvedValue(revokedPlugin),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    const pluginsCard = await screen.findByTestId("plugins-settings-card");
    expect(within(pluginsCard).getByTestId("plugins-isolation-notice")).toHaveTextContent(
      "python -I"
    );

    // Initially disabled: Test, Accept, and Enable are strictly blocked.
    expect(within(pluginsCard).getByTestId("plugin-status-text-utils")).toHaveTextContent(
      "Wyłączony"
    );
    expect(within(pluginsCard).getByTestId("plugin-test-btn-text-utils")).toBeDisabled();
    expect(within(pluginsCard).getByTestId("plugin-accept-btn-text-utils")).toBeDisabled();
    expect(within(pluginsCard).getByTestId("plugin-enable-btn-text-utils")).toBeDisabled();

    // 1. Validate -> status "Zwalidowany", unlocks isolated tests.
    fireEvent.click(within(pluginsCard).getByTestId("plugin-validate-btn-text-utils"));
    await waitFor(() => {
      expect(transport.validatePlugin).toHaveBeenCalledWith("text-utils");
      expect(within(pluginsCard).getByTestId("plugin-status-text-utils")).toHaveTextContent(
        "Zwalidowany"
      );
    });
    expect(within(pluginsCard).getByTestId("plugin-test-btn-text-utils")).not.toBeDisabled();
    expect(within(pluginsCard).getByTestId("plugin-accept-btn-text-utils")).toBeDisabled();

    // 2. Isolated tests -> status "Przetestowany", unlocks explicit acceptance.
    fireEvent.click(within(pluginsCard).getByTestId("plugin-test-btn-text-utils"));
    await waitFor(() => {
      expect(transport.testPlugin).toHaveBeenCalledWith("text-utils");
      expect(within(pluginsCard).getByTestId("plugin-status-text-utils")).toHaveTextContent(
        "Przetestowany"
      );
      expect(within(pluginsCard).getByTestId("plugin-test-report-text-utils")).toHaveTextContent(
        "42 ms"
      );
    });
    expect(within(pluginsCard).getByTestId("plugin-accept-btn-text-utils")).not.toBeDisabled();
    expect(within(pluginsCard).getByTestId("plugin-enable-btn-text-utils")).toBeDisabled();

    // 3. Accept -> status "Zaakceptowany", unlocks Enable.
    fireEvent.click(within(pluginsCard).getByTestId("plugin-accept-btn-text-utils"));
    await waitFor(() => {
      expect(transport.acceptPlugin).toHaveBeenCalledWith("text-utils");
      expect(within(pluginsCard).getByTestId("plugin-status-text-utils")).toHaveTextContent(
        "Zaakceptowany"
      );
    });
    expect(within(pluginsCard).getByTestId("plugin-enable-btn-text-utils")).not.toBeDisabled();

    // 4. Enable -> status "Aktywny", shows Disable and Revoke.
    fireEvent.click(within(pluginsCard).getByTestId("plugin-enable-btn-text-utils"));
    await waitFor(() => {
      expect(transport.enablePlugin).toHaveBeenCalledWith("text-utils");
      expect(within(pluginsCard).getByTestId("plugin-status-text-utils")).toHaveTextContent(
        "Aktywny"
      );
    });

    // 5. Disable -> status returns to "Zaakceptowany".
    fireEvent.click(within(pluginsCard).getByTestId("plugin-disable-btn-text-utils"));
    await waitFor(() => {
      expect(transport.disablePlugin).toHaveBeenCalledWith("text-utils");
      expect(within(pluginsCard).getByTestId("plugin-status-text-utils")).toHaveTextContent(
        "Zaakceptowany"
      );
    });

    // 6. Revoke -> status returns to "Wyłączony" and Enable is blocked again.
    fireEvent.click(within(pluginsCard).getByTestId("plugin-revoke-btn-text-utils"));
    await waitFor(() => {
      expect(transport.revokePlugin).toHaveBeenCalledWith("text-utils");
      expect(within(pluginsCard).getByTestId("plugin-status-text-utils")).toHaveTextContent(
        "Wyłączony"
      );
    });
    expect(within(pluginsCard).getByTestId("plugin-enable-btn-text-utils")).toBeDisabled();
  });

  it("displays validation issues for rejected plugin and tamper warning for modified plugin while blocking activation", async () => {
    const rejectedPlugin: PluginRecord = {
      ...MOCK_PLUGIN_DISABLED,
      id: "unsafe-plugin",
      name: "Unsafe Plugin",
      status: "rejected",
      validation: {
        passed: false,
        sha256: MOCK_PLUGIN_DISABLED.sha256,
        issues: [
          {
            code: "FORBIDDEN_IMPORT",
            severity: "error",
            message: "Niedozwolony import 'subprocess'.",
            location: "plugin.py:1",
          },
        ],
      },
    };
    const tamperedPlugin: PluginRecord = {
      ...MOCK_PLUGIN_DISABLED,
      id: "tampered-plugin",
      name: "Tampered Plugin",
      status: "tampered",
      accepted: false,
      enabled: false,
    };

    const transport = makeTransport({
      listPlugins: vi.fn().mockResolvedValue({
        plugins: [rejectedPlugin, tamperedPlugin],
        isolation_notice: "Izolacja procesu potomnego aktywna.",
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    const pluginsCard = await screen.findByTestId("plugins-settings-card");

    expect(within(pluginsCard).getByTestId("plugin-status-unsafe-plugin")).toHaveTextContent(
      "Odrzucony"
    );
    expect(
      within(pluginsCard).getByTestId("plugin-validation-report-unsafe-plugin")
    ).toHaveTextContent("FORBIDDEN_IMPORT");
    expect(within(pluginsCard).getByTestId("plugin-test-btn-unsafe-plugin")).toBeDisabled();
    expect(within(pluginsCard).getByTestId("plugin-accept-btn-unsafe-plugin")).toBeDisabled();
    expect(within(pluginsCard).getByTestId("plugin-enable-btn-unsafe-plugin")).toBeDisabled();

    expect(within(pluginsCard).getByTestId("plugin-status-tampered-plugin")).toHaveTextContent(
      "Zmodyfikowany / wymaga ponownej akceptacji"
    );
    expect(
      within(pluginsCard).getByTestId("plugin-tampered-warning-tampered-plugin")
    ).toBeInTheDocument();
    expect(within(pluginsCard).getByTestId("plugin-enable-btn-tampered-plugin")).toBeDisabled();
  });
});
