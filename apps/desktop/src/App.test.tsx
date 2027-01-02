import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SPACE_OFF, STEERING_OFF, STEERING_ON } from "./aetherspace/testing";
import App from "./App";
import { ApiClientError, type AetherTransport } from "./services/apiClient";
import type {
  DesktopSettings,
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
  readiness: { core_backend: true },
  database: MOCK_STATUS.database,
  tools: [
    { name: "python", available: true, version: "3.13.17 (64bit)", path: "python.exe", details: null },
  ],
};

const MOCK_AI_OFFLINE: AIStatusResponse = {
  provider: "gemini",
  api_key_configured: false,
  storage_backend: "local_secret_file",
  base_url: "https://generativelanguage.googleapis.com",
  configured_model: "gemini-3.5-flash-lite",
  selected_model: "gemini-3.5-flash-lite",
  available_models: ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
  provider_available: false,
  model_available: false,
  ready: false,
  status: "not_configured",
  status_message: "Podaj klucz API w Settings → AI / Gemini, aby uruchomić rozmowy i inteligentny routing.",
  warning: null,
  local_execution_notice: "Narzędzia systemowe, sandbox i uprawnienia R0–R4 działają wyłącznie lokalnie.",
  capabilities: { streaming: true, local: false, requires_network: true },
};

const MOCK_AI_READY: AIStatusResponse = {
  ...MOCK_AI_OFFLINE,
  api_key_configured: true,
  provider_available: true,
  model_available: true,
  ready: true,
  status: "ready",
  status_message: "Połączono z Google Gemini (gemini-3.5-flash-lite).",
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
    updateAIConfig: vi.fn().mockResolvedValue({ ...MOCK_AI_READY, configured_model: "gemini-2.5-pro" }),
    testAIConnection: vi.fn().mockResolvedValue({
      ok: true,
      provider: "gemini",
      model: "gemini-3.5-flash-lite",
      message: "Połączenie z Google Gemini (gemini-3.5-flash-lite) działa poprawnie.",
      models: ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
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

  it("allows updating configured Gemini model in Settings view", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
    });
    render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-ai"));
    const modelSelect = await screen.findByTestId("gemini-model-select");
    fireEvent.change(modelSelect, { target: { value: "gemini-2.5-pro" } });

    await waitFor(() => {
      expect(transport.updateAIConfig).toHaveBeenCalledWith({ model: "gemini-2.5-pro" });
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

    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-permissions"));
    await waitFor(() => {
      expect(screen.getByTestId("tool-registry-card")).toBeInTheDocument();
      expect(screen.getByText("notes.save")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Historia" }));
    fireEvent.click(await screen.findByRole("button", { name: "Dziennik zadań" }));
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

    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-permissions"));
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

  it("renders TaskTile in the stage under the Orb", async () => {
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
      expect(screen.getByTestId("orb-hud-task-slot")).toBeInTheDocument();
    });
    const stage = screen.getByTestId("orb-hud-stage");
    expect(stage).toHaveAttribute("data-content", "task");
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

    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-memory"));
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

  it("renders AI chat bubble inside OrbHudStage once, with no duplicate outside of it", async () => {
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
            model: "gemini-3.5-flash-lite",
            fits_vram: true,
            warning: null,
          },
        });
        onEvent({ event: "token", data: { delta: "Jestem asystentem AETHER.", model: "gemini-3.5-flash-lite" } });
        onEvent({
          event: "done",
          data: {
            conversation_id: "default",
            assistant_message: {
              id: "hud-m2",
              conversation_id: "default",
              role: "assistant",
              content: "Jestem asystentem AETHER.",
              model: "gemini-3.5-flash-lite",
              created_at: "2026-12-06T19:10:01Z",
            },
            model: "gemini-3.5-flash-lite",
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

    expect(stage).toHaveAttribute("data-content", "chat");
    expect(within(stage).queryByTestId("orb-hud-task-slot")).not.toBeInTheDocument();

    // Model & provider metadata + user/assistant content displayed cleanly inside HUD bubble.
    expect(within(stage).getByTestId("chat-model-label")).toHaveTextContent("gemini-3.5-flash-lite");
    expect(within(stage).getByText("Kim jesteś?")).toBeInTheDocument();
    expect(within(stage).getByText("Jestem asystentem AETHER.")).toBeInTheDocument();

    // Dismissing hides the HUD bubble cleanly and exposes subtle reopen control.
    fireEvent.click(screen.getByTestId("dismiss-chat-btn"));
    expect(screen.queryByTestId("ai-conversation-card")).not.toBeInTheDocument();
    expect(screen.queryByTestId("orb-hud-chat-slot")).not.toBeInTheDocument();
    expect(stage).toHaveAttribute("data-content", "idle");

    fireEvent.click(screen.getByTestId("reopen-chat-btn"));
    expect(within(stage).getByTestId("ai-conversation-card")).toBeInTheDocument();
    expect(within(stage).getByTestId("orb-hud-chat-slot")).toBeInTheDocument();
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
    expect(within(stage).getByTestId("orb-hud-chat-slot")).toBeInTheDocument();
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
      expect(within(stage).getByTestId("orb-hud-task-slot")).toBeInTheDocument();
    });
    expect(within(stage).queryByTestId("orb-hud-chat-slot")).not.toBeInTheDocument();
    expect(screen.queryByTestId("ai-conversation-card")).not.toBeInTheDocument();

    // User can switch back to the saved conversation in HUD via reopen button.
    fireEvent.click(screen.getByTestId("reopen-chat-btn"));
    expect(within(stage).getByTestId("ai-conversation-card")).toBeInTheDocument();
    expect(within(stage).getByTestId("orb-hud-chat-slot")).toBeInTheDocument();
    expect(within(stage).queryByTestId("orb-hud-task-slot")).not.toBeInTheDocument();
  });

  it("shows Gemini API not_configured status cleanly when API key is missing", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_OFFLINE),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    expect(screen.getByTestId("gemini-hud-indicator")).toHaveTextContent("Gemini · Brak klucza");
    expect(screen.getByTestId("command-gemini-status-bar")).toHaveTextContent("Brak klucza");

    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-ai"));
    const geminiCard = await screen.findByTestId("gemini-ai-settings-card");
    expect(within(geminiCard).getByTestId("gemini-key-status")).toHaveTextContent("Brak klucza");
    expect(within(geminiCard).getByTestId("gemini-security-notice")).toBeInTheDocument();
  });

  it("configures Gemini API key, clears input after save without localStorage, tests connection, and deletes key cleanly", async () => {
    window.localStorage.clear();

    let currentAiState: AIStatusResponse = { ...MOCK_AI_OFFLINE };

    const updateAIConfig = vi.fn().mockImplementation(async (payload) => {
      const nextKeyConfigured = payload.clear_api_key
        ? false
        : payload.api_key
          ? true
          : currentAiState.api_key_configured;
      const nextModel = payload.model ?? currentAiState.selected_model;
      currentAiState = {
        ...currentAiState,
        api_key_configured: nextKeyConfigured,
        configured_model: nextModel,
        selected_model: nextModel,
        provider_available: nextKeyConfigured,
        model_available: nextKeyConfigured,
        ready: nextKeyConfigured,
        status: nextKeyConfigured ? "ready" : "not_configured",
        status_message: nextKeyConfigured
          ? `Połączono z Google Gemini (${nextModel}).`
          : "Podaj klucz API w Settings → AI / Gemini.",
      };
      return currentAiState;
    });

    const transport = makeTransport({
      getAIStatus: vi.fn().mockImplementation(async () => currentAiState),
      updateAIConfig,
      testAIConnection: vi.fn().mockResolvedValue({
        ok: true,
        provider: "gemini",
        model: "gemini-2.5-pro",
        message: "Połączenie z Google Gemini (gemini-2.5-pro) działa poprawnie.",
        models: ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-ai"));
    await screen.findByTestId("gemini-ai-settings-card");

    // 1. Save API key via password input and confirm input clears immediately & nothing touches localStorage.
    const keyInput = screen.getByTestId("gemini-api-key-input") as HTMLInputElement;
    expect(keyInput.type).toBe("password");
    expect(keyInput.getAttribute("autocomplete")).toBe("off");
    fireEvent.change(keyInput, { target: { value: "demo-secret-key-value" } });
    fireEvent.click(screen.getByTestId("gemini-save-key-btn"));

    await waitFor(() => {
      expect(updateAIConfig).toHaveBeenCalledWith({ api_key: "demo-secret-key-value" });
      expect(screen.getByTestId("gemini-key-status")).toHaveTextContent("Klucz skonfigurowany");
    });
    expect(keyInput.value).toBe("");
    expect(window.localStorage.length).toBe(0);

    // 2. Select Gemini model.
    fireEvent.change(screen.getByTestId("gemini-model-select"), {
      target: { value: "gemini-2.5-pro" },
    });
    await waitFor(() => {
      expect(updateAIConfig).toHaveBeenCalledWith({ model: "gemini-2.5-pro" });
    });

    // 3. Test connection.
    fireEvent.click(screen.getByTestId("gemini-test-connection-btn"));
    await waitFor(() => {
      expect(transport.testAIConnection).toHaveBeenCalled();
      expect(screen.getByTestId("gemini-test-result")).toHaveTextContent("działa poprawnie");
    });

    // 4. Clear API key -> reverts cleanly to not_configured.
    fireEvent.click(screen.getByTestId("gemini-clear-key-btn"));
    await waitFor(() => {
      expect(updateAIConfig).toHaveBeenCalledWith({ clear_api_key: true });
      expect(screen.getByTestId("gemini-key-status")).toHaveTextContent("Brak klucza");
    });
    fireEvent.click(screen.getByRole("button", { name: "Czat" }));
    expect(screen.getByTestId("gemini-hud-indicator")).toHaveTextContent("Gemini · Brak klucza");
  });

  it("displays Gemini API and local R0-R4 execution badges in Assistant HUD and chat bubble", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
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
            model: "gemini-3.5-flash-lite",
            warning: null,
            provider: "gemini",
          },
        });
        onEvent({
          event: "token",
          data: {
            delta: "Odpowiedź z Gemini.",
            model: "gemini-3.5-flash-lite",
            provider: "gemini",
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
              model: "gemini-3.5-flash-lite",
              created_at: "2026-12-06T20:00:01Z",
              provider: "gemini",
            },
            model: "gemini-3.5-flash-lite",
            eval_count: 8,
            provider: "gemini",
          },
        });
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    // Gemini + local R0-R4 indicators visible in header and command bar.
    expect(screen.getByTestId("gemini-hud-indicator")).toHaveTextContent("Gemini · gemini-3.5-flash-lite");
    expect(screen.getByTestId("command-gemini-status-bar")).toHaveTextContent("kontrola R0–R4 odbywa się lokalnie");

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Podsumuj architekturę" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("ai-conversation-card")).toBeInTheDocument();
    });

    const stage = screen.getByTestId("orb-hud-stage");
    const card = within(stage).getByTestId("ai-conversation-card");
    expect(within(card).getByText("Odpowiedź z Gemini.")).toBeInTheDocument();
    expect(within(stage).getByTestId("orb-hud-chat-slot")).toBeInTheDocument();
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
      expect(transport.speakVoice).toHaveBeenCalledWith({
        text: "Odpowiadam głosowo.",
        wait: false,
        reply: true,
      });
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

    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-ai"));
    // Shortcut is ignored when focused inside a password input (API key field).
    const passwordInput = await screen.findByTestId("gemini-api-key-input");
    passwordInput.focus();
    fireEvent.keyDown(passwordInput, { ctrlKey: true, shiftKey: true, code: "Space", key: " " });
    expect(transport.startVoiceSession).not.toHaveBeenCalled();

    fireEvent.click(await screen.findByTestId("settings-tab-voice"));
    const voiceCard = await screen.findByTestId("voice-settings-card");

    // Honest diagnostics badges shown for Audio Input, STT, TTS.
    expect(within(voiceCard).getByTestId("voice-diag-audio-input")).toHaveTextContent("Brak urządzenia");
    expect(within(voiceCard).getByTestId("voice-diag-stt")).toHaveTextContent("Niedostępny");
    expect(within(voiceCard).getByTestId("voice-diag-tts")).toHaveTextContent("Tryb fallback");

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
    fireEvent.click(screen.getByTestId("composer-menu-btn"));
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

    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-vision"));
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

    fireEvent.click(screen.getByRole("button", { name: "Wtyczki" }));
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

    fireEvent.click(screen.getByRole("button", { name: "Wtyczki" }));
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

describe("Settings tabs, spoken replies and documents", () => {
  const DESKTOP_SETTINGS: DesktopSettings = {
    autostart_enabled: false,
    floating_orb_always_on_top: true,
    clipboard_quick_actions_enabled: false,
    minimize_to_tray: true,
    command_bar_shortcut: "Alt+P",
  };

  const voiceWith = (
    settings: Partial<VoiceStatusResponse["settings"]>,
    rest: Partial<VoiceStatusResponse> = {}
  ): VoiceStatusResponse => ({
    ...MOCK_VOICE_IDLE,
    ...rest,
    settings: { ...MOCK_VOICE_IDLE.settings, ...settings },
  });

  const chatTransport = (overrides: Partial<AetherTransport>) =>
    makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
      routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "test" }),
      streamAIChat: vi.fn().mockImplementation(async (_command, onEvent) => {
        onEvent({
          event: "done",
          data: {
            assistant_message: {
              id: "a1",
              conversation_id: "default",
              role: "assistant",
              content: "Odpowiedź testowa.",
              created_at: "2026-12-29T12:00:00Z",
            },
            model: "gemini-3.5-flash-lite",
          },
        });
      }),
      ...overrides,
    });

  const waitUntilReady = () =>
    waitFor(() => expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy"));

  const submit = (text: string) => {
    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: text } });
    fireEvent.submit(input.closest("form")!);
  };

  it("hides AetherSpace behind the ENABLE_AETHER_SPACE feature flag without starting the camera", async () => {
    const startAetherSpace = vi.fn();
    const createTask = vi.fn();
    const transport = chatTransport({
      createTask,
      startAetherSpace,
      getAetherSpaceStatus: vi.fn().mockResolvedValue(SPACE_OFF),
      routeCommand: vi.fn().mockResolvedValue({ route: "navigate", view: "aetherspace", reason: "test" }),
    });
    render(<App transport={transport} />);
    await waitUntilReady();

    expect(screen.queryByRole("button", { name: "AetherSpace" })).not.toBeInTheDocument();
    submit("Otwórz AetherSpace");
    expect(screen.queryByTestId("aetherspace-scene")).not.toBeInTheDocument();
    expect(startAetherSpace).not.toHaveBeenCalled();
    expect(createTask).not.toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
  });

  it("starts Hand Steering only from its switch and turns it off with the Kill-Switch", async () => {
    const startHandSteering = vi.fn().mockResolvedValue(STEERING_ON);
    const transport = chatTransport({
      startHandSteering,
      getHandSteeringStatus: vi.fn().mockResolvedValue(STEERING_OFF),
      getAetherSpaceStatus: vi.fn().mockResolvedValue(SPACE_OFF),
      triggerKillSwitch: vi.fn().mockResolvedValue({ status: "ok" }),
    });
    render(<App transport={transport} />);
    await waitUntilReady();
    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(await screen.findByTestId("settings-tab-vision"));
    const badge = await screen.findByTestId("hand-steering-status-badge");
    expect(badge).toHaveTextContent("Wyłączone");
    expect(startHandSteering).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("hand-steering-toggle"));
    await waitFor(() => expect(badge).toHaveTextContent("Kamera włączona"));
    fireEvent.keyDown(window, { key: "F9", code: "F9", ctrlKey: true, altKey: true });
    await waitFor(() => expect(badge).toHaveTextContent("Wyłączone"));
  });

  it("renders only the active settings tab and shows session usage counters", async () => {
    const transport = makeTransport({
      getAIUsage: vi.fn().mockResolvedValue({
        requests: 3,
        failed_requests: 0,
        prompt_tokens: 120,
        output_tokens: 45,
        total_tokens: 165,
      }),
    });
    render(<App transport={transport} />);
    await waitUntilReady();

    fireEvent.click(screen.getByTestId("gemini-hud-indicator"));
    expect(await screen.findByTestId("usage-total")).toHaveTextContent("165");
    expect(screen.getByTestId("usage-requests")).toHaveTextContent("3");
    expect(screen.queryByTestId("voice-settings-card")).not.toBeInTheDocument();

    fireEvent.click(await screen.findByTestId("settings-tab-voice"));
    expect(screen.queryByTestId("gemini-ai-settings-card")).not.toBeInTheDocument();
    expect(screen.getByRole("tabpanel")).toHaveAccessibleName("Głos i Audio");
  });

  it("saves the reply style in the backend and says which voices use the internet", async () => {
    const updateAIConfig = vi
      .fn()
      .mockResolvedValue({ ...MOCK_AI_READY, response_style: "detailed" });
    const voices = [
      { id: "pl-PL-MarekNeural", name: "Marek (Neural — naturalny, męski)", online: true },
      { id: "pl-PL-aether-calm", name: "Adam (Offline — Windows SAPI5)", online: false },
    ].map((voice) => ({ ...voice, language: "pl-PL", engine: "test", available: true }));
    const online = voiceWith({ default_voice_id: "pl-PL-MarekNeural" }, { voices });
    const offline = voiceWith({ default_voice_id: "pl-PL-aether-calm" }, { voices });
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue({ ...MOCK_AI_READY, response_style: "short" }),
      updateAIConfig,
      getVoiceStatus: vi.fn().mockResolvedValue(online),
      updateVoiceSettings: vi.fn().mockResolvedValue(offline),
    });
    render(<App transport={transport} />);
    await waitUntilReady();
    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));

    fireEvent.click(await screen.findByTestId("settings-tab-ai"));
    const style = await screen.findByTestId<HTMLSelectElement>("gemini-response-style-select");
    expect(style.value).toBe("short");
    fireEvent.change(style, { target: { value: "detailed" } });
    await waitFor(() => expect(style.value).toBe("detailed"));
    expect(updateAIConfig).toHaveBeenCalledWith({ response_style: "detailed" });

    fireEvent.click(await screen.findByTestId("settings-tab-voice"));
    const label = await screen.findByTestId("voice-privacy-label");
    expect(label).toHaveTextContent("Wysyła czytany tekst do usługi Microsoft");
    fireEvent.change(screen.getByTestId("voice-default-select"), {
      target: { value: "pl-PL-aether-calm" },
    });
    await waitFor(() => expect(label).toHaveTextContent("100% offline"));
  });

  it.each([
    [{ online: true, model_loaded: true, device: "cuda" as const }, "XTTS CUDA"],
    [{ online: true, model_loaded: false, device: "cuda" as const }, "XTTS ładuje się"],
    [{ online: false, model_loaded: false, device: null }, "Zastępczy"],
  ])("tells in the rail whether the cloned voice really speaks: %o", async (state, label) => {
    // The clone is always on the list of voices, also when its server is switched off.
    const clone = { id: "xtts_local:clone", name: "Lokalny klon", language: "multi", engine: "xtts_local", available: true };
    const getXtts = vi.fn().mockResolvedValue({
      url: "http://127.0.0.1:8770", language: "pl", voice: "custom_ref.wav", voices: ["custom_ref.wav"], ...state,
    });
    const status = voiceWith({ default_voice_id: clone.id }, { voices: [clone] });
    render(<App transport={makeTransport({ getVoiceStatus: vi.fn().mockResolvedValue(status), getXtts })} />);
    await waitFor(() => expect(screen.getByTestId("rail-status")).toHaveTextContent(label));
  });

  it("saves the Orb shortcut preset and reports a failed save", async () => {
    const updateDesktopSettings = vi
      .fn()
      .mockResolvedValueOnce({ ...DESKTOP_SETTINGS, command_bar_shortcut: "Ctrl+Alt+A" })
      .mockRejectedValueOnce(new ApiClientError("Zapis nieudany.", 500));
    const transport = makeTransport({
      getDesktopSettings: vi.fn().mockResolvedValue(DESKTOP_SETTINGS),
      updateDesktopSettings,
    });
    render(<App transport={transport} />);
    await waitUntilReady();
    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));

    const select = await screen.findByTestId<HTMLSelectElement>("command-bar-shortcut-select");
    await waitFor(() => expect(transport.getDesktopSettings).toHaveBeenCalled());
    expect(select.value).toBe("Alt+P");
    fireEvent.change(select, { target: { value: "Ctrl+Alt+A" } });
    await waitFor(() => expect(select.value).toBe("Ctrl+Alt+A"));
    expect(updateDesktopSettings).toHaveBeenCalledWith({ command_bar_shortcut: "Ctrl+Alt+A" });

    await waitFor(() => expect(select).toBeEnabled());
    fireEvent.change(select, { target: { value: "disabled" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Zapis nieudany.");
    expect(select.value).toBe("Ctrl+Alt+A");
  });

  it("reads replies aloud only when enabled, and Esc interrupts them", async () => {
    let voice = voiceWith({ auto_speak_replies: true });
    const transport = chatTransport({
      getVoiceStatus: vi.fn().mockImplementation(async () => voice),
      speakVoice: vi.fn().mockImplementation(async ({ text }) => {
        voice = { ...voice, speaking: true, state: "speaking" };
        return {
          started: true,
          spoken: false,
          interrupted: false,
          fallback_to_browser_tts: false,
          text,
          voice_id: "pl-PL-aether-neutral",
          speech_rate: 1,
          volume: 0.8,
          status: voice,
        };
      }),
      interruptVoice: vi.fn().mockImplementation(async () => {
        voice = { ...voice, speaking: false, state: "idle" };
        return voice;
      }),
    });
    render(<App transport={transport} />);
    await waitUntilReady();
    submit("Cześć");

    await waitFor(() =>
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Mówię...")
    );
    expect(transport.speakVoice).toHaveBeenCalledWith({ text: "Odpowiedź testowa.", wait: false, reply: true });
    expect(screen.getByTestId("orb-eyes")).toHaveAttribute("data-mood", "talk");

    fireEvent.keyDown(window, { key: "Escape" });
    await waitUntilReady();
    expect(transport.interruptVoice).toHaveBeenCalledTimes(1);
  });

  it("lets the backend read a streamed reply without repeating it, and Esc stops it mid-stream", async () => {
    let endStream: () => void = () => {};
    const transport = chatTransport({
      getVoiceStatus: vi.fn().mockResolvedValue(voiceWith({ auto_speak_replies: true })),
      streamAIChat: vi.fn().mockImplementation(async (_message, onEvent) => {
        onEvent({ event: "token", data: { content: "Pierwsze zdanie. " } });
        await new Promise<void>((resolve) => (endStream = resolve));
        onEvent({
          event: "done",
          data: {
            conversation_id: "default",
            assistant_message: {
              id: "a1",
              conversation_id: "default",
              role: "assistant",
              content: "Pierwsze zdanie. Drugie.",
              model: "gemini",
              created_at: "2026-12-06T20:00:00Z",
            },
            eval_count: 2,
            speech_handled: true,
          },
        });
      }),
      interruptVoice: vi.fn().mockResolvedValue(voiceWith({ auto_speak_replies: true })),
    });
    render(<App transport={transport} />);
    await waitUntilReady();
    submit("Cześć");
    await waitFor(() => expect(transport.streamAIChat).toHaveBeenCalled());
    expect(vi.mocked(transport.streamAIChat).mock.calls[0][3]).toBe(true);

    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(transport.interruptVoice).toHaveBeenCalled());

    endStream();
    await screen.findByTestId("speak-message-btn");
    await waitUntilReady();
    expect(transport.speakVoice).not.toHaveBeenCalled();
  });

  it("stays silent by default but reads a chosen message on request", async () => {
    const transport = chatTransport({
      getVoiceStatus: vi.fn().mockResolvedValue(voiceWith({})),
      speakVoice: vi.fn().mockRejectedValue(new ApiClientError("Brak głośnika.", 503)),
    });
    render(<App transport={transport} />);
    await waitUntilReady();
    submit("Cześć");
    const speakButton = await screen.findByTestId("speak-message-btn");
    await waitUntilReady();
    expect(transport.speakVoice).not.toHaveBeenCalled();

    fireEvent.click(speakButton);
    expect(await screen.findByText("Brak głośnika.")).toBeInTheDocument();
  });

  it("routes each locally transcribed utterance exactly once", async () => {
    let voice = voiceWith({}, { transcript_seq: 4, last_transcript: "stare", live_microphone: true });
    const transport = makeTransport({ getVoiceStatus: vi.fn().mockImplementation(async () => voice) });
    render(<App transport={transport} />);
    await waitUntilReady();
    expect(transport.routeCommand).not.toHaveBeenCalled();

    voice = { ...voice, transcript_seq: 5, last_transcript: "Sprawdź pogodę" };
    await waitFor(() => expect(transport.routeCommand).toHaveBeenCalledTimes(1), { timeout: 2500 });
    expect(transport.routeCommand).toHaveBeenCalledWith("Sprawdź pogodę");
    const calls = vi.mocked(transport.getVoiceStatus).mock.calls.length;
    await waitFor(
      () => expect(vi.mocked(transport.getVoiceStatus).mock.calls.length).toBeGreaterThan(calls),
      { timeout: 2500 }
    );
    expect(transport.routeCommand).toHaveBeenCalledTimes(1);
  });

  it("interrupts its own speech for a new spoken command instead of calling itself busy", async () => {
    let voice = voiceWith({}, { transcript_seq: 1, last_transcript: "stare", live_microphone: true, speaking: true, state: "speaking" });
    const transport = makeTransport({
      getVoiceStatus: vi.fn().mockImplementation(async () => voice),
      interruptVoice: vi.fn().mockImplementation(async () => ({ ...voice, speaking: false, state: "listening" })),
    });
    render(<App transport={transport} />);
    await waitFor(() => expect(vi.mocked(transport.getVoiceStatus).mock.calls.length).toBeGreaterThan(1), { timeout: 2500 });
    voice = { ...voice, transcript_seq: 2, last_transcript: "Która godzina" };
    await waitFor(() => expect(transport.routeCommand).toHaveBeenCalledWith("Która godzina"), { timeout: 2500 });
    expect(transport.interruptVoice).toHaveBeenCalled();
    expect(screen.queryByText(/poprzednie polecenie jeszcze trwa/)).not.toBeInTheDocument();
  });

  it("says it is busy only while a task is running", async () => {
    let voice = voiceWith({}, { transcript_seq: 1, last_transcript: "stare", live_microphone: true });
    const transport = makeTransport({
      getVoiceStatus: vi.fn().mockImplementation(async () => voice),
      routeCommand: vi.fn().mockImplementation(() => new Promise(() => undefined)),
    });
    render(<App transport={transport} />);
    await waitUntilReady();
    submit("Pierwsze");
    await waitFor(() => expect(transport.routeCommand).toHaveBeenCalledTimes(1));
    voice = { ...voice, transcript_seq: 2, last_transcript: "Drugie" };
    expect(await screen.findByText(/poprzednie polecenie jeszcze trwa/, {}, { timeout: 2500 })).toBeInTheDocument();
    expect(transport.routeCommand).toHaveBeenCalledTimes(1);
  });

  it("asks for the target of an unclear command without calling the model", async () => {
    const reason = "Brak konkretnego celu. Podaj nazwę programu lub adres.";
    const transport = chatTransport({ routeCommand: vi.fn().mockResolvedValue({ route: "chat", source: "clarify", reason }) });
    render(<App transport={transport} />);
    await waitUntilReady();
    submit("Open that thing");
    expect(await screen.findByText(reason)).toBeInTheDocument();
    expect(transport.streamAIChat).not.toHaveBeenCalled();
  });

  it("sends a dropped document to Gemini only after explicit consent, then forgets it", async () => {
    const transport = chatTransport({
      extractDocument: vi.fn().mockResolvedValue({
        document_id: "doc-1",
        filename: "umowa.txt",
        char_count: 5,
        truncated: false,
        secrets_masked: false,
        preview: "Treść",
      }),
      askDocument: vi.fn().mockResolvedValue({
        document_id: "doc-1",
        filename: "umowa.txt",
        answer: "Krótkie streszczenie.",
        model: "gemini-3.5-flash-lite",
        truncated: false,
      }),
      forgetDocument: vi.fn().mockResolvedValue({ removed: true }),
    });
    render(<App transport={transport} />);
    await waitUntilReady();

    const file = new File(["Treść"], "umowa.txt", { type: "text/plain" });
    const dataTransfer = { types: ["Files"], files: [file], dropEffect: "none" };
    fireEvent.dragOver(window, { dataTransfer });
    expect(screen.getByTestId("file-drop-zone")).toBeInTheDocument();
    fireEvent.drop(window, { dataTransfer });
    // The frame names the file and waits for a choice; nothing is read before it.
    expect(screen.getByTestId("file-drop-zone")).toHaveTextContent("umowa.txt");
    expect(transport.extractDocument).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Streść" }));

    const summarize = await screen.findByTestId("document-action-summarize");
    expect(screen.queryByTestId("file-drop-zone")).not.toBeInTheDocument();
    expect(transport.extractDocument).toHaveBeenCalledWith("umowa.txt", expect.any(String));
    expect(summarize).toBeDisabled();
    fireEvent.click(summarize);
    expect(transport.askDocument).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("document-consent"));
    fireEvent.click(summarize);
    expect(await screen.findByTestId("document-answer")).toHaveTextContent("Krótkie streszczenie.");
    expect(transport.askDocument).toHaveBeenCalledWith("doc-1", "summarize", undefined);

    fireEvent.click(screen.getByTestId("document-dismiss-btn"));
    expect(transport.forgetDocument).toHaveBeenCalledWith("doc-1");
    expect(screen.queryByTestId("document-panel")).not.toBeInTheDocument();
  });

  it("rejects unsupported files without reading them", async () => {
    const transport = makeTransport({ extractDocument: vi.fn() });
    render(<App transport={transport} />);
    await waitUntilReady();
    fireEvent.change(screen.getByTestId("document-file-input"), {
      target: { files: [new File(["x"], "program.exe")] },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Nieobsługiwany typ pliku");
    expect(transport.extractDocument).not.toHaveBeenCalled();
  });

  const quick = async (text: string) => {
    fireEvent.click(screen.getByTestId("dock-orb"));
    const input = screen.getByTestId("quick-command-input");
    fireEvent.change(input, { target: { value: text } });
    await act(async () => void fireEvent.submit(input.closest("form")!));
  };

  it("keeps a short answer to the quick bar in a pill and opens the chat for a long one", async () => {
    let content = "Jest 12:30.";
    const transport = chatTransport({
      streamAIChat: vi.fn().mockImplementation(async (_command, onEvent) =>
        onEvent({
          event: "done",
          data: { assistant_message: { id: content.slice(0, 5), conversation_id: "default", role: "assistant", content, created_at: "" }, model: "m" },
        })
      ),
    });
    render(<App transport={transport} />);
    await waitUntilReady();
    fireEvent.click(screen.getByRole("button", { name: "Historia" }));
    await quick("Która godzina?");
    await waitFor(() => expect(screen.getByTestId("micro-pill")).toHaveTextContent("Jest 12:30."));
    expect(screen.getByTestId("workspace-title")).toHaveTextContent("Pliki i historia");
    content = "Długa odpowiedź. ".repeat(20);
    await quick("Opowiedz więcej");
    await waitFor(() => expect(screen.getByTestId("workspace-title")).toHaveTextContent("AETHER Czat"));
    expect(screen.getByTestId("ai-conversation-card")).toHaveTextContent("Długa odpowiedź.");
  });

  it("opens /help and changes the face with /mood without asking the backend", async () => {
    const transport = chatTransport({});
    render(<App transport={transport} />);
    await waitUntilReady();
    submit("/help");
    expect(await screen.findByTestId("help-sheet")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("help-sheet")).not.toBeInTheDocument();
    submit("/mood boop");
    await waitFor(() => expect(screen.getByTestId("orb-geometry")).toHaveClass("orb-boop"));
    expect(transport.routeCommand).not.toHaveBeenCalled();
  });

  it("keeps the draft of the composer while other views are open", async () => {
    render(<App transport={chatTransport({})} />);
    await waitUntilReady();
    fireEvent.change(screen.getByLabelText("Polecenie dla AETHER"), { target: { value: "niedokończone" } });
    for (const name of ["Wtyczki", "Historia", "Ustawienia", "Czat"]) {
      fireEvent.click(screen.getByRole("button", { name }));
    }
    expect(screen.getByLabelText("Polecenie dla AETHER")).toHaveValue("niedokończone");
    expect(window.localStorage).toHaveLength(0);
  });

  it("finds an option in Settings and confirms only a change that was really saved", async () => {
    const settings = { theme: "obsidian-glass", orb_eyes_enabled: true, orb_panel_side: "right" } as DesktopSettings;
    const updateDesktopSettings = vi.fn().mockResolvedValueOnce(settings).mockRejectedValueOnce(new Error("Baza jest zajęta."));
    render(<App transport={chatTransport({ getDesktopSettings: vi.fn().mockResolvedValue(settings), updateDesktopSettings })} />);
    await waitUntilReady();
    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.change(await screen.findByTestId("settings-search"), { target: { value: "xtts" } });
    fireEvent.click(within(screen.getByTestId("settings-results")).getByRole("button", { name: /Lokalny klon/ }));
    expect(screen.getByTestId("settings-tab-voice")).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByTestId("settings-tab-general"));
    const eyes = await screen.findByTestId("orb-eyes-toggle");
    await waitFor(() => expect(eyes).toBeEnabled());
    fireEvent.click(eyes);
    await waitFor(() => expect(screen.getByTestId("settings-saved")).toHaveTextContent("Zapisano ✓"));
    await waitFor(() => expect(screen.getByTestId("orb-eyes-toggle")).toBeEnabled());
    fireEvent.click(screen.getByTestId("orb-eyes-toggle"));
    expect(await screen.findByText("Baza jest zajęta.")).toHaveAttribute("role", "alert");
    expect(screen.getByTestId("settings-saved")).toBeEmptyDOMElement();
  });

  it("starts a new conversation from the chat card", async () => {
    const transport = chatTransport({});
    render(<App transport={transport} />);
    await waitUntilReady();
    submit("Cześć");
    fireEvent.click(await screen.findByRole("button", { name: "Nowa rozmowa" }));
    await waitFor(() =>
      expect(screen.queryByTestId("ai-conversation-card")).not.toBeInTheDocument()
    );
    expect(transport.clearCurrentConversation).toHaveBeenCalledTimes(1);
  });

  it("keeps the old conversation when a new one starts, and reopens it from the history", async () => {
    const old = {
      conversation: { id: "old", title: "Plan nauki", created_at: "", updated_at: "" },
      messages: [
        {
          id: "m1",
          conversation_id: "old",
          role: "assistant" as const,
          content: "Zacznij od matematyki.",
          model: "gemini",
          created_at: "",
        },
      ],
    };
    const transport = chatTransport({
      startConversation: vi.fn().mockResolvedValue({ ...old, messages: [] }),
      openConversation: vi.fn().mockResolvedValue(old),
      listConversations: vi.fn().mockResolvedValue({
        current_id: "new",
        conversations: [
          { id: "old", title: "Plan nauki", created_at: "", updated_at: "2026-12-29T10:00:00Z", message_count: 1 },
        ],
      }),
    });
    render(<App transport={transport} />);
    await waitUntilReady();
    submit("Cześć");
    fireEvent.click(await screen.findByRole("button", { name: "Nowa rozmowa" }));
    await waitFor(() => expect(transport.startConversation).toHaveBeenCalledTimes(1));
    expect(transport.clearCurrentConversation).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Historia" }));
    fireEvent.click(await screen.findByText("Plan nauki"));
    expect(await screen.findByText("Zacznij od matematyki.")).toBeInTheDocument();
    expect(transport.openConversation).toHaveBeenCalledWith("old");
    expect(screen.queryByTestId("conversation-history")).not.toBeInTheDocument();
  });

  it("asks for consent on the TaskTile before a clipboard text is sent, then shows the result", async () => {
    const waiting: TaskRecord = {
      ...RUNNING_TASK,
      title: "Schowek: Popraw tekst",
      status: "waiting_for_approval",
      pending_approval: {
        id: "appr-clip",
        task_id: RUNNING_TASK.id,
        step_id: "s",
        tool_name: "clipboard.ai_action",
        operation_summary: "Schowek: Popraw tekst",
        target_resources: ["Google Gemini"],
        expected_effect: "Wysłanie tekstu",
        risk_level: "R2",
        reversible: true,
        sends_data_externally: true,
        arguments: {},
        status: "pending",
        decision_reason: null,
        created_at: "",
        decided_at: null,
        consumed_at: null,
      },
    };
    const transport = makeTransport({
      getDesktopSettings: vi
        .fn()
        .mockResolvedValue({ ...DESKTOP_SETTINGS, clipboard_quick_actions_enabled: true }),
      startClipboardAction: vi.fn().mockResolvedValue(waiting),
      getTask: vi.fn().mockImplementation(async () =>
        vi.mocked(transport.decideApproval).mock.calls.length > 0
          ? { ...COMPLETED_TASK, result: { summary: "Popraw tekst: gotowe.", content: "Ala ma kota." } }
          : waiting
      ),
    });
    render(<App transport={transport} />);
    await waitUntilReady();
    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    await waitFor(() => expect(transport.getDesktopSettings).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "Czat" }));
    vi.spyOn(window, "getSelection").mockReturnValue({ toString: () => "ala ma kota" } as Selection);
    await waitFor(() => {
      fireEvent.copy(document.body);
      expect(screen.getByTestId("clipboard-quick-actions-bar")).toBeInTheDocument();
    });
    expect(transport.startClipboardAction).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Popraw styl i gramatykę" }));
    expect(await screen.findByTestId("approval-prompt")).toHaveTextContent("Wysyła dane poza komputer");
    expect(transport.startClipboardAction).toHaveBeenCalledWith("fix", "ala ma kota");

    fireEvent.click(screen.getByTestId("approve-button"));
    expect(await screen.findByTestId("task-result-preview")).toHaveTextContent("Ala ma kota.");
    expect(transport.decideApproval).toHaveBeenCalledWith("appr-clip", true);
  });

  it("shows a fired reminder in every view until it is confirmed", async () => {
    const now = Date.now() / 1000;
    const due = { id: "r1", kind: "reminder" as const, text: "trening", created_at: now, due_at: now, status: "due", late: false };
    const transport = makeTransport({
      getReminders: vi.fn().mockResolvedValue({ now, active: [], due: [due] }),
      removeReminder: vi.fn().mockResolvedValue({ now, active: [], due: [] }),
    });
    render(<App transport={transport} />);
    expect(await screen.findByTestId("micro-pill")).toHaveTextContent("Przypomnienie: trening");
    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.click(screen.getByRole("button", { name: "Potwierdź: trening" }));
    await waitFor(() => expect(screen.queryByTestId("micro-pill")).not.toBeInTheDocument());
    expect(transport.removeReminder).toHaveBeenCalledWith("r1");
    expect(window.localStorage.length).toBe(0);
  });
});

describe("three-zone layout", () => {
  const narrowWindow = () =>
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("max-width"),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
  const settings = { theme: "obsidian-glass", orb_eyes_enabled: true, orb_panel_side: "left" } as DesktopSettings;

  it("keeps the Orb beside every view, on the side stored in the backend", async () => {
    render(<App transport={makeTransport({ getDesktopSettings: vi.fn().mockResolvedValue(settings) })} />);
    await waitFor(() => expect(screen.getByTestId("orb-dock")).toHaveAttribute("data-side", "left"));
    expect(within(screen.getByTestId("orb-dock")).getByTestId("orb-eyes")).toBeInTheDocument();
    expect(within(screen.getByTestId("chat-scroll")).queryByTestId("orb-geometry")).not.toBeInTheDocument();
    for (const name of ["Wtyczki", "Historia", "Ustawienia"]) {
      fireEvent.click(screen.getByRole("button", { name }));
      expect(screen.getByTestId("orb-dock")).toBeInTheDocument();
    }
    expect(window.localStorage).toHaveLength(0);
  });

  it("hides the Orb behind a button in a narrow window", async () => {
    narrowWindow();
    render(<App transport={makeTransport()} />);
    expect(screen.queryByTestId("orb-dock")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("orb-dock-toggle"));
    expect(screen.getByTestId("orb-dock")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy"));
    fireEvent.click(screen.getByTestId("dock-orb"));
    fireEvent.click(within(screen.getByTestId("orb-dock-bar")).getByRole("button", { name: "Wtyczki" }));
    expect(screen.queryByTestId("orb-dock")).not.toBeInTheDocument();
    expect(await screen.findByTestId("plugins-settings-card")).toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});

describe("assistant features in the app", () => {
  const ready = async () =>
    waitFor(() => expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy"));
  const send = (value: string) => {
    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value } });
    fireEvent.submit(input.closest("form")!);
  };

  it("copies text from the screen with /ocr and never asks the router or Gemini", async () => {
    const transport = makeTransport({
      copyRegionText: vi.fn().mockResolvedValue({ cancelled: false, text: "Faktura\n12,50 zł" }),
      routeCommand: vi.fn(),
      analyzeVision: vi.fn(),
    });
    render(<App transport={transport} pollIntervalMs={50} />);
    await ready();
    send("/ocr");
    expect(await screen.findByTestId("command-notice")).toHaveTextContent("Faktura 12,50 zł");
    expect(transport.routeCommand).not.toHaveBeenCalled();
    expect(transport.analyzeVision).not.toHaveBeenCalled();
  });

  it("searches the user's files with /ask-docs, and with the switch for ordinary text", async () => {
    const done = { ...RUNNING_TASK, id: "ask-1", status: "completed" } as TaskRecord;
    const askKnowledge = vi.fn().mockResolvedValue(done);
    const routeCommand = vi.fn().mockResolvedValue({ route: "task" });
    render(<App transport={makeTransport({ askKnowledge, routeCommand })} pollIntervalMs={50} />);
    await ready();
    send("/ask-docs kiedy jest egzamin");
    await waitFor(() => expect(askKnowledge).toHaveBeenCalledWith("kiedy jest egzamin"));
    fireEvent.click(screen.getByTestId("composer-menu-btn"));
    const toggle = screen.getByTestId("search-files-toggle");
    expect(toggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-checked", "true");
    await waitFor(() => expect(screen.getByLabelText("Polecenie dla AETHER")).toBeEnabled());
    send("gdzie jest plan lekcji");
    await waitFor(() => expect(askKnowledge).toHaveBeenLastCalledWith("gdzie jest plan lekcji"));
    expect(routeCommand).not.toHaveBeenCalled();
    expect(window.localStorage).toHaveLength(0);
  });

  it("turns the microphone on only for /voice-note and closes the note with the Kill-Switch", async () => {
    const recording = { state: "recording", seconds: 1, max_seconds: 60, text: "", error: null };
    const startVoiceNote = vi.fn().mockResolvedValue(recording);
    const transport = makeTransport({ startVoiceNote, getVoiceNote: vi.fn().mockResolvedValue(recording) });
    render(<App transport={transport} pollIntervalMs={50} />);
    await ready();
    expect(startVoiceNote).not.toHaveBeenCalled();
    send("/voice-note");
    expect(await screen.findByText("Nagrywam 1 / 60 s")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "F9", ctrlKey: true, altKey: true });
    await waitFor(() => expect(screen.queryByTestId("voice-note-panel")).not.toBeInTheDocument());
  });

  it("keeps bubbles hidden during Do Not Disturb and shows them under the bell", async () => {
    const now = Date.now() / 1000;
    const due = { id: "r1", kind: "timer" as const, text: "herbata", created_at: now, due_at: now, status: "due", late: false };
    const dnd = { active: true, manual: true, rule: null };
    const transport = makeTransport({
      getReminders: vi.fn().mockResolvedValue({ now, active: [], due: [due], unread: 1, dnd }),
      getNotifications: vi.fn().mockResolvedValue({
        items: [{ id: 1, kind: "timer", text: "Timer: herbata", created_at: now, read: false }],
        unread: 1,
        dnd,
      }),
    });
    render(<App transport={transport} pollIntervalMs={50} />);
    const bell = await screen.findByRole("button", {
      name: "Powiadomienia, nieprzeczytane: 1, nie przeszkadzać włączone",
    });
    expect(screen.queryByTestId("micro-pill")).not.toBeInTheDocument();
    fireEvent.click(bell);
    expect(await screen.findByTestId("notification")).toHaveTextContent("Timer: herbata");
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("notifications-panel")).not.toBeInTheDocument());
  });

  it("lets the Orb nod to the music in Do Not Disturb, and shows the half-moon when it stops", async () => {
    const now = Date.now() / 1000;
    const dnd = { active: true, manual: true, rule: null };
    const media = { available: true, playing: true, title: "Lofi", artist: "Radio" };
    const getOrbWidget = vi.fn().mockResolvedValue({ media, cpu_percent: 5, ram_percent: 40 });
    const controlMedia = vi.fn().mockResolvedValue({});
    const transport = makeTransport({
      getDesktopSettings: vi.fn().mockResolvedValue({ floating_orb_always_on_top: true, orb_widget_enabled: true } as DesktopSettings),
      getReminders: vi.fn().mockResolvedValue({ now, active: [], due: [], unread: 0, dnd }),
      getOrbWidget,
      controlMedia,
    });
    render(<App transport={transport} pollIntervalMs={50} />);
    const look = () => screen.getByTestId("orb-geometry").dataset.orbVisualState;
    await waitFor(() => expect(look()).toBe("music"));
    getOrbWidget.mockResolvedValue({ media: { ...media, playing: false }, cpu_percent: 5, ram_percent: 40 });
    fireEvent.click(screen.getByRole("button", { name: "Wstrzymaj odtwarzanie" }));
    await waitFor(() => expect(look()).toBe("focus"));
    expect(controlMedia).toHaveBeenCalledWith("play_pause");
  });

  it("applies the saved theme and accent to the whole window", async () => {
    const settings = {
      autostart_enabled: false,
      floating_orb_always_on_top: true,
      clipboard_quick_actions_enabled: false,
      minimize_to_tray: true,
      theme: "obsidian-matte",
      accent: "ice",
    } as DesktopSettings;
    render(<App transport={makeTransport({ getDesktopSettings: vi.fn().mockResolvedValue(settings) })} />);
    await waitFor(() => expect(document.documentElement.dataset.accent).toBe("ice"));
    expect(document.documentElement.dataset.theme).toBe("obsidian-matte");
    expect(window.localStorage).toHaveLength(0);
  });
});

describe("operator layer in the app", () => {
  const ready = async () =>
    waitFor(() => expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy"));
  const send = (value: string) => {
    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value } });
    fireEvent.submit(input.closest("form")!);
  };
  const mic = (muted: boolean) => ({
    muted, hardware: true, device: null, message: muted ? "Mikrofon wyciszony." : "Mikrofon aktywny.", note: null,
  });

  it("mutes with /mute, the button and Ctrl+Shift+M, without AI and without a trace in the chat", async () => {
    let muted = false;
    const toggleMicrophone = vi.fn(async () => mic((muted = !muted)));
    const muteMicrophone = vi.fn(async (next: boolean) => mic((muted = next)));
    const routeCommand = vi.fn();
    const getMicrophone = vi.fn(async () => mic(muted));
    render(<App transport={makeTransport({ getMicrophone, toggleMicrophone, muteMicrophone, routeCommand })} pollIntervalMs={50} />);
    await ready();
    await screen.findByTestId("mic-mute-btn");
    send("/mute");
    expect(await screen.findByTestId("command-notice")).toHaveTextContent("Mikrofon wyciszony.");
    expect(screen.getByTestId("mic-mute-btn")).toHaveAttribute("aria-pressed", "true");
    send("/wycisz off");
    await waitFor(() => expect(muteMicrophone).toHaveBeenCalledWith(false));
    await waitFor(() => expect(screen.getByTestId("mic-mute-btn")).toHaveAttribute("aria-pressed", "false"));
    fireEvent.click(screen.getByTestId("mic-mute-btn"));
    await waitFor(() => expect(toggleMicrophone).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.getByTestId("mic-mute-btn")).toHaveAttribute("aria-pressed", "true"));
    fireEvent.keyDown(window, { code: "KeyM", key: "M", ctrlKey: true, shiftKey: true });
    await waitFor(() => expect(toggleMicrophone).toHaveBeenCalledTimes(3));
    expect(routeCommand).not.toHaveBeenCalled();
    expect(screen.queryByText("/mute")).not.toBeInTheDocument();
    expect(window.localStorage).toHaveLength(0);
    expect(window.sessionStorage).toHaveLength(0);
  });

  it("runs the scene and the quick context action with the chosen shortcuts", async () => {
    const settings = {
      autostart_enabled: false, floating_orb_always_on_top: true, clipboard_quick_actions_enabled: false, minimize_to_tray: true,
      scene_shortcut: "Ctrl+Alt+G", context_shortcut: "F8",
    } as DesktopSettings;
    const runSceneShortcut = vi.fn().mockResolvedValue({ ...RUNNING_TASK, id: "scene-1", status: "completed" } as TaskRecord);
    const quickContext = vi.fn().mockResolvedValue({
      kind: "code", title: "Wykryto kod", detail: "Python · 3 wierszy", preview: "def add(a, b):", char_count: 40, ai_ready: true,
    });
    const startClipboardAction = vi.fn();
    const saveClipboardNote = vi.fn().mockResolvedValue({ result: { summary: "Zapisano w skarbcu: def add." } });
    const getDesktopSettings = vi.fn().mockResolvedValue(settings);
    render(<App transport={makeTransport({ getDesktopSettings, runSceneShortcut, quickContext, startClipboardAction, saveClipboardNote })} pollIntervalMs={50} />);
    await ready();
    await waitFor(() => {
      fireEvent.keyDown(window, { code: "F8", key: "F8" });
      expect(quickContext).toHaveBeenCalled();
    });
    expect(await screen.findByTestId("quick-context")).toHaveTextContent("Python · 3 wierszy");
    fireEvent.click(screen.getByTestId("quick-context-note"));
    expect(await screen.findByTestId("quick-context-answer")).toHaveTextContent("Zapisano w skarbcu: def add.");
    expect(startClipboardAction).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("quick-context-back"));
    expect(await screen.findByTestId("quick-context-translate")).toBeEnabled();
    fireEvent.click(screen.getByLabelText("Zamknij akcje schowka"));
    expect(screen.queryByTestId("quick-context")).not.toBeInTheDocument();
    fireEvent.keyDown(window, { code: "KeyG", key: "g", ctrlKey: true, altKey: true });
    await waitFor(() => expect(runSceneShortcut).toHaveBeenCalledTimes(1));
  });
});

describe("animations of the Orb", () => {
  it("rest while the window is hidden or in the background", () => {
    const motion = () => document.documentElement.dataset.motion;
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    const focused = vi.spyOn(document, "hasFocus").mockReturnValue(true);
    try {
      render(<App transport={makeTransport()} />);
      expect(motion()).toBe("active");
      focused.mockReturnValue(false);
      fireEvent.blur(window);
      expect(motion()).toBe("background");
      hidden.mockReturnValue(true);
      fireEvent(document, new Event("visibilitychange"));
      expect(motion()).toBe("hidden");
    } finally {
      hidden.mockRestore();
      focused.mockRestore();
    }
  });
});

describe("Ctrl+K palette and slash commands in the app", () => {
  const ready = async () =>
    waitFor(() => expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy"));
  const send = (value: string) => {
    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value } });
    fireEvent.submit(input.closest("form")!);
  };

  it("toggles the palette with Ctrl+K only and opens a settings tab from it", async () => {
    render(<App transport={makeTransport()} pollIntervalMs={50} />);
    await ready();
    fireEvent.keyDown(window, { key: "k", ctrlKey: true, altKey: true });
    fireEvent.keyDown(window, { key: "k", ctrlKey: true, shiftKey: true });
    expect(screen.queryByTestId("command-palette")).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const input = await screen.findByTestId("palette-input");
    fireEvent.change(input, { target: { value: "uprawnienia" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(await screen.findByTestId("settings-tab-permissions")).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByTestId("command-palette")).not.toBeInTheDocument();
    expect(window.localStorage).toHaveLength(0);
  });

  it("sends /timer through the ordinary router and applies /voice and /style directly", async () => {
    const routeCommand = vi.fn().mockResolvedValue({ route: "task" });
    const updateVoiceSettings = vi.fn().mockResolvedValue(MOCK_VOICE_IDLE);
    const updateAIConfig = vi.fn().mockResolvedValue(MOCK_AI_READY);
    const transport = makeTransport({ routeCommand, updateVoiceSettings, updateAIConfig });
    render(<App transport={transport} pollIntervalMs={50} />);
    await ready();
    send("/voice radio");
    expect(await screen.findByTestId("command-notice")).toHaveTextContent("Radio / Taktyczny");
    expect(updateVoiceSettings).toHaveBeenCalledWith({ voice_effect: "radio" });
    send("/style krotki");
    await waitFor(() => expect(updateAIConfig).toHaveBeenCalledWith({ response_style: "short" }));
    send("/nieznana");
    expect(await screen.findByText(/Nie znam komendy \/nieznana/)).toBeInTheDocument();
    expect(routeCommand).not.toHaveBeenCalled();
    send("/timer 10m herbata");
    await waitFor(() => expect(routeCommand).toHaveBeenCalledWith("ustaw timer na 10 min: herbata"));
  });

  it("opens a plugin named in /plugin and runs a scene by a part of its name", async () => {
    const transport = makeTransport({
      listPlugins: vi.fn().mockResolvedValue(MOCK_PLUGINS_LIST),
      getScenes: vi.fn().mockResolvedValue([{ id: "s1", name: "Tryb nauki", steps: [] }]),
      runScene: vi.fn().mockRejectedValue(new ApiClientError("Inne zadanie jeszcze trwa.", 409)),
    });
    render(<App transport={transport} pollIntervalMs={50} />);
    await ready();
    send("/run nauki");
    expect(await screen.findByText("Inne zadanie jeszcze trwa.")).toBeInTheDocument();
    expect(transport.runScene).toHaveBeenCalledWith("s1");
    send("/plugin text-utils");
    expect(await within(await screen.findByTestId("command-palette")).findByText(/jest wyłączona/)).toBeInTheDocument();
  });
});
