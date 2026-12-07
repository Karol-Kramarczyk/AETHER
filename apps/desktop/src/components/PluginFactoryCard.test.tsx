import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import {
  ApiClientError,
  generatePluginCandidate,
  getPluginCandidates,
  httpTransport,
  installPluginCandidate,
  rejectPluginCandidate,
  type AetherTransport,
} from "../services/apiClient";
import type {
  AIStatusResponse,
  DiagnosticsResponse,
  PermissionsStatusResponse,
  PluginCandidate,
  PluginCandidateListResponse,
  PluginListResponse,
  PluginRecord,
  StatusResponse,
} from "../types/system";
import { PluginFactoryCard } from "./PluginFactoryCard";

const SAMPLE_PENDING_CANDIDATE: PluginCandidate = {
  candidate_id: "cand-csv-01",
  plugin_id: "csv-summary",
  name: "CSV Summary Tool",
  version: "0.1.0",
  manifest_version: "1.0",
  description: "Analizuje kolumny i statystyki plików CSV w katalogu roboczym.",
  risk_level: "R0",
  status: "ready_for_approval",
  enabled: false,
  ast_passed: true,
  tests_passed: true,
  attempts_used: 2,
  max_attempts: 3,
  used_heavy_brain: false,
  code_preview:
    "def summarize_csv(text: str) -> dict:\n    rows = [r for r in text.splitlines() if r.strip()]\n    return {'rows': len(rows)}\n",
  test_code_preview:
    "def test_summarize_csv():\n    assert summarize_csv('a,b\\n1,2') == {'rows': 2}\n",
  manifest: {
    schema_version: "1.0",
    id: "csv-summary",
    name: "CSV Summary Tool",
    version: "0.1.0",
    risk_level: "R0",
    enabled: false,
  },
  attempts: [
    {
      attempt: 1,
      ast_valid: true,
      ast_issues: [],
      tests_passed: false,
      returncode: 1,
      traceback_excerpt: "AssertionError: expected 2 rows, got 1",
      duration_ms: 142,
    },
    {
      attempt: 2,
      ast_valid: true,
      ast_issues: [],
      tests_passed: true,
      returncode: 0,
      traceback_excerpt: "",
      duration_ms: 98,
    },
  ],
  created_at: "2026-12-07T11:30:00Z",
  error: null,
};

const SAMPLE_INSTALLED_CANDIDATE: PluginCandidate = {
  ...SAMPLE_PENDING_CANDIDATE,
  status: "installed",
  enabled: false,
};

const SAMPLE_FAILED_CANDIDATE: PluginCandidate = {
  candidate_id: "cand-bad-02",
  plugin_id: "bad-net-plugin",
  name: "Unsafe Network Script",
  version: "0.1.0",
  manifest_version: "1.0",
  description: "Próba użycia niedozwolonego modułu sieciowego.",
  risk_level: "R2",
  status: "failed",
  enabled: false,
  ast_passed: false,
  tests_passed: false,
  attempts_used: 3,
  max_attempts: 3,
  used_heavy_brain: true,
  code_preview: "import subprocess\n",
  test_code_preview: "",
  manifest: {},
  attempts: [
    {
      attempt: 1,
      ast_valid: false,
      ast_issues: ["Forbidden import: subprocess"],
      tests_passed: false,
      returncode: null,
      traceback_excerpt: "",
      duration_ms: 15,
    },
  ],
  created_at: "2026-12-07T11:00:00Z",
  error: "Przekroczono limit 3 prób naprawczych — walidator AST odrzucił import subprocess.",
};

const INSTALLED_PLUGIN_RECORD: PluginRecord = {
  id: "csv-summary",
  schema_version: "1.0",
  name: "CSV Summary Tool",
  version: "0.1.0",
  description: "Analizuje kolumny i statystyki plików CSV w katalogu roboczym.",
  author: "AETHER Plugin Factory",
  entrypoint: "plugin.py",
  capabilities: ["text_processing"],
  permissions: { filesystem: { read: [], write: [] }, network: false, admin: false },
  risk_level: "R0",
  tools: [{ name: "summarize_csv", description: "Podsumowanie CSV", risk_level: "R0" }],
  status: "disabled",
  sha256: "1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef",
  accepted: false,
  enabled: false,
};

const BASE_STATUS: StatusResponse = {
  status: "online",
  orb_state: "idle",
  version: "1.2.0",
  host: "127.0.0.1",
  port: 8765,
  session_id: "sess-pf-1",
  uptime_seconds: 24,
  database: {
    db_path: "C:\\Users\\Test\\AppData\\Local\\AETHER\\data\\aether.db",
    exists: true,
    sqlite_version: "3.50.4",
    schema_version: 7,
    session_count: 1,
    event_count: 4,
    task_count: 0,
    message_count: 0,
  },
  recent_events: [],
};

const BASE_DIAGNOSTICS: DiagnosticsResponse = {
  collected_at: "2026-12-07T11:45:00Z",
  platform: { system: "Windows", release: "11", machine: "AMD64" },
  readiness: { core_backend: true, local_ai: true },
  database: BASE_STATUS.database,
  tools: [],
};

const BASE_AI_STATUS: AIStatusResponse = {
  provider: "ollama",
  provider_available: true,
  base_url: "http://127.0.0.1:11434",
  configured_model: "qwen2.5:3b",
  model_available: true,
  ready: true,
  status_message: "Lokalny model gotowy.",
  routing_warning: null,
  capabilities: { streaming: true, local: true, requires_network: false },
  cloud_enabled: false,
  installed_models: [],
  recommended_models: [],
  active_provider: "ollama",
  cloud_active: false,
  cloud_notice: null,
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

function makePluginFactoryAppTransport(overrides: Partial<AetherTransport> = {}): AetherTransport {
  return {
    getHealth: vi
      .fn()
      .mockResolvedValue({ status: "ok", service: "aether-backend", version: "1.2.0" }),
    getStatus: vi.fn().mockResolvedValue(BASE_STATUS),
    getDiagnostics: vi.fn().mockResolvedValue(BASE_DIAGNOSTICS),
    createTask: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    getCurrentTask: vi.fn().mockResolvedValue(null),
    listTasks: vi.fn().mockResolvedValue([]),
    getTask: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    pauseTask: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    resumeTask: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    cancelTask: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    getAIStatus: vi.fn().mockResolvedValue(BASE_AI_STATUS),
    updateAIConfig: vi.fn().mockResolvedValue(BASE_AI_STATUS),
    getCloudAiConfig: vi.fn().mockResolvedValue({
      provider: "gemini",
      enabled: false,
      api_key_configured: false,
      storage_backend: "local_secret_file",
      selected_model: "gemini-2.5-flash",
      available_models: ["gemini-2.5-flash"],
      status: "disabled",
      warning: null,
    }),
    updateCloudAiConfig: vi.fn().mockResolvedValue(BASE_AI_STATUS),
    testCloudAiConnection: vi.fn().mockResolvedValue({
      ok: true,
      provider: "gemini",
      model: "gemini-2.5-flash",
      message: "OK",
      models: ["gemini-2.5-flash"],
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
    routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "test" }),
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
    getPlaybooks: vi.fn().mockResolvedValue({ playbooks: [], total: 0 }),
    deletePlaybook: vi.fn().mockResolvedValue({ deleted: true, id: "pb-1" }),
    getSessionRecovery: vi.fn().mockResolvedValue({
      recoverable_task: null,
      environment_check: null,
    }),
    resumeRecoveredTask: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    dismissRecoveredTask: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    getVoiceStatus: vi.fn().mockRejectedValue(new ApiClientError("Voice disabled", 503)),
    updateVoiceSettings: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    startVoiceSession: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    stopVoiceSession: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    interruptVoice: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    speakVoice: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    submitVoiceUtterance: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    getVisionStatus: vi.fn().mockRejectedValue(new ApiClientError("Vision disabled", 503)),
    analyzeVision: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    listPlugins: vi.fn().mockResolvedValue({ plugins: [], isolation_notice: "" }),
    refreshPlugins: vi.fn().mockResolvedValue({ plugins: [], isolation_notice: "" }),
    validatePlugin: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    testPlugin: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    acceptPlugin: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    enablePlugin: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    disablePlugin: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    revokePlugin: vi.fn().mockRejectedValue(new ApiClientError("Not used")),
    getPluginCandidates: vi.fn().mockResolvedValue({ candidates: [], total: 0 }),
    generatePluginCandidate: vi.fn().mockResolvedValue(SAMPLE_PENDING_CANDIDATE),
    installPluginCandidate: vi.fn().mockResolvedValue({
      candidate: SAMPLE_INSTALLED_CANDIDATE,
      installed: true,
      plugin_id: SAMPLE_INSTALLED_CANDIDATE.plugin_id,
    }),
    rejectPluginCandidate: vi.fn().mockResolvedValue({
      candidate_id: SAMPLE_PENDING_CANDIDATE.candidate_id,
      status: "rejected",
    }),
    ...overrides,
  };
}

describe("PluginFactoryCard", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  it("renders candidate metadata (manifest 1.0, risk level, AST OK, Pytest OK, attempts 2/3, default disabled notice) and expandable code preview", () => {
    const onInstall = vi.fn();
    const onReject = vi.fn();

    render(
      <PluginFactoryCard
        variant="settings"
        candidatesData={{
          candidates: [SAMPLE_PENDING_CANDIDATE, SAMPLE_FAILED_CANDIDATE],
          total: 2,
        }}
        onInstall={onInstall}
        onReject={onReject}
      />
    );

    const card = screen.getByTestId("plugin-factory-settings-card");
    expect(card).toHaveTextContent("Self-Healing Plugin Factory (2)");

    const pendingItem = within(card).getByTestId("plugin-candidate-item-cand-csv-01");
    expect(within(pendingItem).getByTestId("plugin-candidate-name-cand-csv-01")).toHaveTextContent(
      "CSV Summary Tool"
    );
    expect(
      within(pendingItem).getByTestId("plugin-candidate-manifest-cand-csv-01")
    ).toHaveTextContent("Manifest 1.0");
    expect(within(pendingItem).getByTestId("plugin-candidate-risk-cand-csv-01")).toHaveTextContent(
      "R0"
    );
    expect(within(pendingItem).getByTestId("plugin-candidate-ast-cand-csv-01")).toHaveTextContent(
      "AST OK"
    );
    expect(
      within(pendingItem).getByTestId("plugin-candidate-pytest-cand-csv-01")
    ).toHaveTextContent("Pytest OK");
    expect(
      within(pendingItem).getByTestId("plugin-candidate-attempts-cand-csv-01")
    ).toHaveTextContent("Próby: 2/3");
    expect(
      within(pendingItem).getByTestId("plugin-candidate-disabled-notice-cand-csv-01")
    ).toHaveTextContent("Domyślnie wyłączony (brak auto-aktywacji)");

    // Code preview is collapsed initially and expands on click with plugin.py / test_plugin.py / manifest.json tabs.
    expect(
      within(pendingItem).queryByTestId("plugin-candidate-code-preview-cand-csv-01")
    ).not.toBeInTheDocument();

    fireEvent.click(within(pendingItem).getByTestId("plugin-candidate-code-toggle-cand-csv-01"));
    const preview = within(pendingItem).getByTestId("plugin-candidate-code-preview-cand-csv-01");
    expect(preview).toHaveTextContent("def summarize_csv");

    fireEvent.click(within(pendingItem).getByTestId("plugin-candidate-tab-tests-cand-csv-01"));
    expect(preview).toHaveTextContent("def test_summarize_csv");

    fireEvent.click(within(pendingItem).getByTestId("plugin-candidate-tab-manifest-cand-csv-01"));
    expect(preview).toHaveTextContent('"schema_version": "1.0"');

    // Expand repair attempts log to inspect attempt #1 failure and attempt #2 pass.
    fireEvent.click(
      within(pendingItem).getByTestId("plugin-candidate-attempts-toggle-cand-csv-01")
    );
    const attemptsList = within(pendingItem).getByTestId(
      "plugin-candidate-attempts-list-cand-csv-01"
    );
    expect(attemptsList).toHaveTextContent("Próba #1");
    expect(attemptsList).toHaveTextContent("AssertionError: expected 2 rows, got 1");
    expect(attemptsList).toHaveTextContent("Próba #2");

    // Failed candidate displays AST error, Pytest error, Heavy Brain badge, and no install button.
    const failedItem = within(card).getByTestId("plugin-candidate-item-cand-bad-02");
    expect(within(failedItem).getByTestId("plugin-candidate-ast-cand-bad-02")).toHaveTextContent(
      "AST Błąd"
    );
    expect(within(failedItem).getByTestId("plugin-candidate-pytest-cand-bad-02")).toHaveTextContent(
      "Pytest Błąd"
    );
    expect(
      within(failedItem).getByTestId("plugin-candidate-heavy-brain-cand-bad-02")
    ).toHaveTextContent("Heavy Brain (Gemini)");
    expect(within(failedItem).getByTestId("plugin-candidate-error-cand-bad-02")).toHaveTextContent(
      "subprocess"
    );
    expect(
      within(failedItem).queryByTestId("plugin-candidate-install-btn-cand-bad-02")
    ).not.toBeInTheDocument();
  });

  it("submits compact generation form with optional plugin name and Heavy Brain R2 toggle", async () => {
    const onGenerate = vi.fn().mockResolvedValue(true);

    render(
      <PluginFactoryCard
        variant="settings"
        candidatesData={{ candidates: [], total: 0 }}
        heavyBrainAvailable={true}
        onGenerate={onGenerate}
        onInstall={vi.fn()}
        onReject={vi.fn()}
      />
    );

    expect(screen.getByTestId("plugin-factory-empty-state")).toBeInTheDocument();

    fireEvent.change(screen.getByTestId("plugin-factory-goal-input"), {
      target: { value: "Narzędzie do parsowania plików CSV" },
    });
    fireEvent.change(screen.getByTestId("plugin-factory-name-input"), {
      target: { value: "csv-summary" },
    });
    fireEvent.click(screen.getByTestId("plugin-factory-heavy-brain-toggle"));

    expect(screen.getByTestId("plugin-factory-heavy-brain-note")).toHaveTextContent("zgody R2");

    fireEvent.submit(screen.getByTestId("plugin-factory-generate-form"));

    await waitFor(() => {
      expect(onGenerate).toHaveBeenCalledWith({
        goal: "Narzędzie do parsowania plików CSV",
        plugin_name: "csv-summary",
        use_heavy_brain: true,
      });
    });
  });

  it("clicking Zainstaluj / Akceptuj in Settings invokes installPluginCandidate, refreshes plugins and candidates, and updates UI", async () => {
    let candidatesState: PluginCandidateListResponse = {
      candidates: [SAMPLE_PENDING_CANDIDATE],
      total: 1,
    };
    let pluginsState: PluginListResponse = {
      plugins: [],
      isolation_notice: "Izolowany proces python -I.",
    };

    const transport = makePluginFactoryAppTransport({
      getPluginCandidates: vi.fn().mockImplementation(async () => candidatesState),
      listPlugins: vi.fn().mockImplementation(async () => pluginsState),
      refreshPlugins: vi.fn().mockImplementation(async () => pluginsState),
      installPluginCandidate: vi.fn().mockImplementation(async (candidateId: string) => {
        candidatesState = { candidates: [SAMPLE_INSTALLED_CANDIDATE], total: 1 };
        pluginsState = {
          plugins: [INSTALLED_PLUGIN_RECORD],
          isolation_notice: "Izolowany proces python -I.",
        };
        return {
          candidate: { ...SAMPLE_INSTALLED_CANDIDATE, candidate_id: candidateId },
          installed: true,
          plugin_id: INSTALLED_PLUGIN_RECORD.id,
        };
      }),
    });

    render(<App transport={transport} pollIntervalMs={50} />);

    // Switch to Settings view
    fireEvent.click(await screen.findByRole("button", { name: "Settings" }));

    const factoryCard = await screen.findByTestId("plugin-factory-settings-card");
    const installBtn = within(factoryCard).getByTestId(
      "plugin-candidate-install-btn-cand-csv-01"
    );
    expect(installBtn).toHaveTextContent("Zainstaluj / Akceptuj");

    fireEvent.click(installBtn);

    await waitFor(() => {
      expect(transport.installPluginCandidate).toHaveBeenCalledWith("cand-csv-01");
      expect(transport.refreshPlugins).toHaveBeenCalled();
      expect(
        within(factoryCard).getByTestId("plugin-candidate-status-cand-csv-01")
      ).toHaveTextContent("Zainstalowany (wyłączony)");
    });

    // Newly installed plugin appears in PluginSettingsCard as disabled (zero auto-activation).
    const pluginsCard = screen.getByTestId("plugins-settings-card");
    expect(within(pluginsCard).getByTestId("plugin-status-csv-summary")).toHaveTextContent(
      "Wyłączony"
    );
    expect(
      within(factoryCard).queryByTestId("plugin-candidate-install-btn-cand-csv-01")
    ).not.toBeInTheDocument();
  });

  it("clicking Odrzuć invokes rejectPluginCandidate and updates/removes pending candidate", async () => {
    let candidatesState: PluginCandidateListResponse = {
      candidates: [SAMPLE_PENDING_CANDIDATE],
      total: 1,
    };

    const transport = makePluginFactoryAppTransport({
      getPluginCandidates: vi.fn().mockImplementation(async () => candidatesState),
      rejectPluginCandidate: vi.fn().mockImplementation(async (candidateId: string) => {
        candidatesState = {
          candidates: [{ ...SAMPLE_PENDING_CANDIDATE, status: "rejected" }],
          total: 1,
        };
        return { candidate_id: candidateId, status: "rejected" as const };
      }),
    });

    render(<App transport={transport} pollIntervalMs={50} />);

    // Pending candidate surfaces in HUD initially; rejecting from HUD calls rejectPluginCandidate and clears HUD.
    const hudCard = await screen.findByTestId("plugin-factory-hud-card");
    const rejectBtn = within(hudCard).getByTestId("plugin-candidate-reject-btn-cand-csv-01");
    expect(rejectBtn).toHaveTextContent("Odrzuć");

    fireEvent.click(rejectBtn);

    await waitFor(() => {
      expect(transport.rejectPluginCandidate).toHaveBeenCalledWith("cand-csv-01");
      expect(screen.queryByTestId("plugin-factory-hud-card")).not.toBeInTheDocument();
      expect(screen.queryByTestId("orb-hud-plugin-factory-slot")).not.toBeInTheDocument();
    });

    // In Settings, the rejected candidate shows status "Odrzucony".
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    const factoryCard = await screen.findByTestId("plugin-factory-settings-card");
    expect(
      within(factoryCard).getByTestId("plugin-candidate-status-cand-csv-01")
    ).toHaveTextContent("Odrzucony");
  });

  it("surfaces pending ready_for_approval candidate cleanly in HUD and keeps HUD uncluttered when none are pending", async () => {
    const emptyTransport = makePluginFactoryAppTransport({
      getPluginCandidates: vi.fn().mockResolvedValue({
        candidates: [SAMPLE_INSTALLED_CANDIDATE, SAMPLE_FAILED_CANDIDATE],
        total: 2,
      }),
    });

    const { unmount } = render(<App transport={emptyTransport} pollIntervalMs={50} />);

    await waitFor(() => {
      expect(emptyTransport.getPluginCandidates).toHaveBeenCalled();
    });

    // No ready_for_approval candidates -> HUD remains uncluttered.
    expect(screen.queryByTestId("orb-hud-plugin-factory-slot")).not.toBeInTheDocument();
    expect(screen.queryByTestId("plugin-factory-hud-card")).not.toBeInTheDocument();

    unmount();

    // Now render with a pending ready_for_approval candidate -> HUD surfaces contextual approval card.
    const pendingTransport = makePluginFactoryAppTransport({
      getPluginCandidates: vi.fn().mockResolvedValue({
        candidates: [SAMPLE_PENDING_CANDIDATE],
        total: 1,
      }),
    });

    render(<App transport={pendingTransport} pollIntervalMs={50} />);

    const hudSlot = await screen.findByTestId("orb-hud-plugin-factory-slot");
    const hudCard = within(hudSlot).getByTestId("plugin-factory-hud-card");
    expect(within(hudCard).getByTestId("plugin-candidate-ast-cand-csv-01")).toHaveTextContent(
      "AST OK"
    );
    expect(within(hudCard).getByTestId("plugin-candidate-pytest-cand-csv-01")).toHaveTextContent(
      "Pytest OK"
    );
    expect(
      within(hudCard).getByTestId("plugin-candidate-install-btn-cand-csv-01")
    ).toHaveTextContent("Zainstaluj / Akceptuj");
    expect(
      within(hudCard).getByTestId("plugin-candidate-reject-btn-cand-csv-01")
    ).toHaveTextContent("Odrzuć");

    // Code preview expands directly inside HUD card for manual inspection before approval.
    fireEvent.click(within(hudCard).getByTestId("plugin-candidate-code-toggle-cand-csv-01"));
    expect(
      within(hudCard).getByTestId("plugin-candidate-code-preview-cand-csv-01")
    ).toHaveTextContent("def summarize_csv");
  });

  it("uses authenticated protected transport headers (X-Aether-UI: 1, credentials: omit) with zero browser storage secrets", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ candidates: [SAMPLE_PENDING_CANDIDATE], total: 1 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(SAMPLE_PENDING_CANDIDATE), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            candidate: SAMPLE_INSTALLED_CANDIDATE,
            installed: true,
            plugin_id: "csv-summary",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ candidate_id: "cand-csv-01", status: "rejected" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );

    expect(httpTransport.getPluginCandidates).toBe(getPluginCandidates);
    expect(httpTransport.generatePluginCandidate).toBe(generatePluginCandidate);
    expect(httpTransport.installPluginCandidate).toBe(installPluginCandidate);
    expect(httpTransport.rejectPluginCandidate).toBe(rejectPluginCandidate);

    const listRes = await getPluginCandidates();
    expect(listRes.total).toBe(1);
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/v1/plugins/factory/candidates",
      expect.objectContaining({
        method: "GET",
        credentials: "omit",
        headers: expect.objectContaining({ "X-Aether-UI": "1" }),
      })
    );

    await generatePluginCandidate({ goal: "CSV parser", plugin_name: "csv-summary" });
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/v1/plugins/factory/generate",
      expect.objectContaining({
        method: "POST",
        credentials: "omit",
        headers: expect.objectContaining({
          "X-Aether-UI": "1",
          "Content-Type": "application/json",
        }),
      })
    );

    const installRes = await installPluginCandidate("cand-csv-01");
    expect(installRes.installed).toBe(true);
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "/api/v1/plugins/factory/candidates/cand-csv-01/install",
      expect.objectContaining({
        method: "POST",
        credentials: "omit",
        headers: expect.objectContaining({ "X-Aether-UI": "1" }),
      })
    );

    const rejectRes = await rejectPluginCandidate("cand-csv-01");
    expect(rejectRes.status).toBe("rejected");
    expect(fetchMock).toHaveBeenNthCalledWith(
      4,
      "/api/v1/plugins/factory/candidates/cand-csv-01/reject",
      expect.objectContaining({
        method: "POST",
        credentials: "omit",
        headers: expect.objectContaining({ "X-Aether-UI": "1" }),
      })
    );

    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });
});
