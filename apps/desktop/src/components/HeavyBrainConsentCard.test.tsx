import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import type { AetherTransport } from "../services/apiClient";
import type {
  AIStatusResponse,
  DiagnosticsResponse,
  HeavyBrainPromptInfo,
  HeavyBrainStatus,
  PermissionsStatusResponse,
  StatusResponse,
  TaskRecord,
} from "../types/system";
import { AetherOrb } from "./AetherOrb";
import { HeavyBrainConsentCard } from "./HeavyBrainConsentCard";
import { OrbHudStage } from "./OrbHudStage";

function makeConsentPrompt(overrides: Partial<HeavyBrainPromptInfo> = {}): HeavyBrainPromptInfo {
  return {
    status: "consent_required",
    consent_id: "consent-hb-1",
    risk_level: "R2",
    sends_data_externally: true,
    api_key_configured: true,
    cloud_enabled: true,
    target_provider: "gemini",
    target_model: "gemini-2.5-flash",
    reason: "Polecenie wymaga wygenerowania skryptu Python do analizy danych.",
    category: "sandbox_script",
    sanitized_preview: "Napisz skrypt Python analizujący logi z kluczem [REDACTED] oraz tokenem [REDACTED].",
    redacted: true,
    secrets_redacted_count: 2,
    data_summary: "Zsanetyzowana treść polecenia (1 krótki prompt, bez lokalnych plików).",
    local_execution_notice:
      "Gemini wygeneruje wyłącznie plan lub kod skryptu. Walidacja AST, uprawnienia R0–R4 i wykonanie odbędą się w 100% lokalnie.",
    ...overrides,
  };
}

function makeMissingKeyPrompt(overrides: Partial<HeavyBrainPromptInfo> = {}): HeavyBrainPromptInfo {
  return {
    status: "missing_api_key",
    risk_level: "R2",
    sends_data_externally: true,
    api_key_configured: false,
    cloud_enabled: false,
    target_provider: "gemini",
    target_model: "gemini-2.5-flash",
    reason: "Zadanie wieloetapowe kwalifikuje się do Heavy Brain.",
    category: "multi_step_plan",
    sanitized_preview: "Zaplanuj analizę repozytorium krok po kroku.",
    redacted: false,
    secrets_redacted_count: 0,
    data_summary: "Zsanetyzowana treść polecenia.",
    settings_hint: "Przejdź do Settings → Cloud AI (Gemini), aby dodać klucz API.",
    ...overrides,
  };
}

const BASE_STATUS: StatusResponse = {
  status: "online",
  orb_state: "idle",
  version: "1.1.0",
  host: "127.0.0.1",
  port: 8765,
  session_id: "sess-hb-1",
  uptime_seconds: 5.0,
  database: {
    db_path: "C:\\Users\\Test\\AppData\\Local\\AETHER\\data\\aether.db",
    exists: true,
    sqlite_version: "3.50.4",
    schema_version: 6,
    session_count: 1,
    event_count: 2,
    task_count: 0,
    message_count: 0,
  },
  recent_events: [],
};

const BASE_DIAGNOSTICS: DiagnosticsResponse = {
  collected_at: "2026-12-07T07:25:00Z",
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
  cloud: {
    provider: "gemini",
    enabled: false,
    api_key_configured: false,
    storage_backend: "local_secret_file",
    selected_model: "gemini-2.5-flash",
    available_models: ["gemini-2.5-flash", "gemini-2.5-pro"],
    status: "not_configured",
    warning: null,
  },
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

const SANDBOX_APPROVAL_TASK: TaskRecord = {
  id: "task-hb-sandbox-1",
  session_id: "sess-hb-1",
  command: "Napisz skrypt Python liczący pliki CSV",
  title: "Heavy Brain · Skrypt Python (Sandbox)",
  task_type: "sandbox_script",
  status: "waiting_for_approval",
  current_step_index: 0,
  current_step: {
    id: "step-hb-1",
    task_id: "task-hb-sandbox-1",
    step_index: 0,
    title: "Uruchomienie skryptu Python w sandboxie",
    description: "Wygenerowany przez Gemini, zweryfikowany lokalnie przez AST.",
    action_type: "tool_call",
    tool_name: "sandbox.run_ephemeral_script",
    status: "waiting_for_approval",
    result: null,
    error: null,
    started_at: "2026-12-07T07:25:01Z",
    completed_at: null,
  },
  steps: [
    {
      id: "step-hb-1",
      task_id: "task-hb-sandbox-1",
      step_index: 0,
      title: "Uruchomienie skryptu Python w sandboxie",
      description: "Wygenerowany przez Gemini, zweryfikowany lokalnie przez AST.",
      action_type: "tool_call",
      tool_name: "sandbox.run_ephemeral_script",
      status: "waiting_for_approval",
      result: null,
      error: null,
      started_at: "2026-12-07T07:25:01Z",
      completed_at: null,
    },
  ],
  progress: { completed_steps: 0, total_steps: 1 },
  pending_approval: {
    id: "appr-hb-sandbox-1",
    task_id: "task-hb-sandbox-1",
    step_id: "step-hb-1",
    tool_name: "sandbox.run_ephemeral_script",
    operation_summary: "Jednorazowy skrypt Python w sandboxie",
    target_resources: ["C:\\Users\\Test\\workspace"],
    expected_effect: "Zlicza pliki CSV w katalogu roboczym.\nNie modyfikuje żadnych plików.",
    risk_level: "R2",
    reversible: true,
    sends_data_externally: false,
    arguments: {
      code: "from pathlib import Path\nprint(len(list(Path('.').glob('*.csv'))))",
      summary: "Zlicza pliki CSV w katalogu roboczym.\nNie modyfikuje żadnych plików.",
      modifies_files: false,
      timeout_seconds: 10,
    },
    status: "pending",
    decision_reason: null,
    created_at: "2026-12-07T07:25:01Z",
    decided_at: null,
    consumed_at: null,
  },
  created_at: "2026-12-07T07:25:01Z",
  started_at: "2026-12-07T07:25:01Z",
  completed_at: null,
  result: null,
  error: null,
};

function makeAppTransport(
  overrides: Partial<AetherTransport> = {},
  heavyBrainStatus: HeavyBrainStatus = {
    available: false,
    api_key_configured: false,
    cloud_enabled: false,
    target_provider: "gemini",
    target_model: "gemini-2.5-flash",
    local_model: "qwen2.5:3b",
    risk_level: "R2",
  }
): AetherTransport {
  return {
    getHealth: vi.fn().mockResolvedValue({ status: "ok", service: "aether-backend", version: "1.1.0" }),
    getStatus: vi.fn().mockResolvedValue(BASE_STATUS),
    getDiagnostics: vi.fn().mockResolvedValue(BASE_DIAGNOSTICS),
    createTask: vi.fn().mockResolvedValue({
      ...SANDBOX_APPROVAL_TASK,
      id: "task-local-1",
      status: "completed",
      pending_approval: null,
      result: { summary: "Wykonano lokalnie." },
    }),
    getCurrentTask: vi.fn().mockResolvedValue(null),
    listTasks: vi.fn().mockResolvedValue([]),
    getTask: vi.fn().mockResolvedValue(SANDBOX_APPROVAL_TASK),
    pauseTask: vi.fn().mockResolvedValue(SANDBOX_APPROVAL_TASK),
    resumeTask: vi.fn().mockResolvedValue(SANDBOX_APPROVAL_TASK),
    cancelTask: vi.fn().mockResolvedValue(SANDBOX_APPROVAL_TASK),
    getAIStatus: vi.fn().mockResolvedValue({
      ...BASE_AI_STATUS,
      cloud: {
        ...BASE_AI_STATUS.cloud!,
        api_key_configured: heavyBrainStatus.api_key_configured,
        enabled: heavyBrainStatus.cloud_enabled,
        status: heavyBrainStatus.api_key_configured ? "ready" : "not_configured",
      },
    }),
    updateAIConfig: vi.fn().mockResolvedValue(BASE_AI_STATUS),
    getCloudAiConfig: vi.fn().mockResolvedValue(BASE_AI_STATUS.cloud!),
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
    routeCommand: vi.fn().mockResolvedValue({ route: "task", reason: "local" }),
    getHeavyBrainStatus: vi.fn().mockResolvedValue(heavyBrainStatus),
    executeHeavyBrain: vi.fn().mockResolvedValue({
      status: "completed",
      mode: "sandbox_script",
      provider: "gemini",
      model: "gemini-2.5-flash",
      task: SANDBOX_APPROVAL_TASK,
      plan_summary: null,
      generated_code: "print('ok')",
      ast_validation: { passed: true, issues: [] },
      local_security_notice: "Wykonanie lokalne w sandboxie wymaga zgody.",
      message: "Wygenerowano skrypt i przekazano do lokalnego zatwierdzenia.",
    }),
    listTools: vi.fn().mockResolvedValue([]),
    getPermissionsStatus: vi.fn().mockResolvedValue(BASE_PERMISSIONS),
    updatePermissionPolicy: vi.fn().mockResolvedValue(BASE_PERMISSIONS),
    decideApproval: vi.fn().mockResolvedValue(SANDBOX_APPROVAL_TASK.pending_approval!),
    startTrustedSession: vi.fn().mockRejectedValue(new Error("not used")),
    revokeTrustedSession: vi.fn().mockResolvedValue(BASE_PERMISSIONS),
    listSecurityEvents: vi.fn().mockResolvedValue([]),
    listMemories: vi.fn().mockResolvedValue({
      entries: [],
      counts: { user: 0, project: 0, system: 0, tasks: 0 },
      matching_tasks: [],
    }),
    createMemory: vi.fn().mockRejectedValue(new Error("not used")),
    updateMemory: vi.fn().mockRejectedValue(new Error("not used")),
    deleteMemory: vi.fn().mockResolvedValue(undefined),
    clearMemoryCategory: vi.fn().mockResolvedValue({ category: "user", deleted_count: 0 }),
    refreshMemory: vi.fn().mockRejectedValue(new Error("not used")),
    getSessionRecovery: vi.fn().mockResolvedValue({ recoverable_task: null, environment_check: null }),
    resumeRecoveredTask: vi.fn().mockRejectedValue(new Error("not used")),
    dismissRecoveredTask: vi.fn().mockResolvedValue(SANDBOX_APPROVAL_TASK),
    getVoiceStatus: vi.fn().mockRejectedValue(new Error("disabled")),
    updateVoiceSettings: vi.fn().mockRejectedValue(new Error("disabled")),
    startVoiceSession: vi.fn().mockRejectedValue(new Error("disabled")),
    stopVoiceSession: vi.fn().mockRejectedValue(new Error("disabled")),
    interruptVoice: vi.fn().mockRejectedValue(new Error("disabled")),
    speakVoice: vi.fn().mockRejectedValue(new Error("disabled")),
    submitVoiceUtterance: vi.fn().mockRejectedValue(new Error("disabled")),
    getVisionStatus: vi.fn().mockRejectedValue(new Error("disabled")),
    analyzeVision: vi.fn().mockRejectedValue(new Error("disabled")),
    listPlugins: vi.fn().mockResolvedValue({ plugins: [], isolation_notice: "" }),
    refreshPlugins: vi.fn().mockResolvedValue({ plugins: [], isolation_notice: "" }),
    validatePlugin: vi.fn().mockRejectedValue(new Error("not used")),
    testPlugin: vi.fn().mockRejectedValue(new Error("not used")),
    acceptPlugin: vi.fn().mockRejectedValue(new Error("not used")),
    enablePlugin: vi.fn().mockRejectedValue(new Error("not used")),
    disablePlugin: vi.fn().mockRejectedValue(new Error("not used")),
    revokePlugin: vi.fn().mockRejectedValue(new Error("not used")),
    ...overrides,
  };
}

describe("HeavyBrainConsentCard", () => {
  it("renders R2 consent card with masked preview, redacted secrets badge, local-only security notice, and approve/deny callbacks", () => {
    const onApprove = vi.fn();
    const onDeny = vi.fn();
    const prompt = makeConsentPrompt();

    render(
      <HeavyBrainConsentCard
        prompt={prompt}
        onApprove={onApprove}
        onDeny={onDeny}
        onOpenSettings={vi.fn()}
        onContinueLocal={vi.fn()}
      />
    );

    const card = screen.getByTestId("heavy-brain-consent-card");
    expect(within(card).getByTestId("heavy-brain-risk-badge")).toHaveTextContent(
      "R2 — Heavy Brain (Gemini API)"
    );
    expect(within(card).getByTestId("heavy-brain-external-badge")).toHaveTextContent(
      "Wysłanie poza 127.0.0.1"
    );
    expect(within(card).getByTestId("heavy-brain-reason")).toHaveTextContent(prompt.reason);
    expect(within(card).getByTestId("heavy-brain-target-model")).toHaveTextContent(
      "gemini-2.5-flash"
    );
    expect(within(card).getByTestId("heavy-brain-data-summary")).toHaveTextContent(
      prompt.data_summary
    );
    expect(within(card).getByTestId("heavy-brain-sanitized-preview")).toHaveTextContent(
      prompt.sanitized_preview
    );
    expect(within(card).getByTestId("heavy-brain-redacted-badge")).toHaveTextContent(
      "Zamaskowano sekrety: 2"
    );
    expect(within(card).getByTestId("heavy-brain-local-notice")).toHaveTextContent(
      "100% lokalnie"
    );

    fireEvent.click(screen.getByTestId("heavy-brain-approve-button"));
    expect(onApprove).toHaveBeenCalledWith("consent-hb-1");

    fireEvent.click(screen.getByTestId("heavy-brain-deny-button"));
    expect(onDeny).toHaveBeenCalledWith("consent-hb-1");
  });

  it("hides redacted badge when no secrets were masked and disables actions while busy", () => {
    const onApprove = vi.fn();
    const onDeny = vi.fn();

    render(
      <HeavyBrainConsentCard
        prompt={makeConsentPrompt({ redacted: false, secrets_redacted_count: 0 })}
        busy={true}
        onApprove={onApprove}
        onDeny={onDeny}
        onOpenSettings={vi.fn()}
        onContinueLocal={vi.fn()}
      />
    );

    expect(screen.queryByTestId("heavy-brain-redacted-badge")).not.toBeInTheDocument();
    const approveBtn = screen.getByTestId("heavy-brain-approve-button");
    const denyBtn = screen.getByTestId("heavy-brain-deny-button");
    expect(approveBtn).toBeDisabled();
    expect(denyBtn).toBeDisabled();
    expect(approveBtn).toHaveTextContent("Wysyłanie do Gemini...");

    fireEvent.click(approveBtn);
    fireEvent.click(denyBtn);
    expect(onApprove).not.toHaveBeenCalled();
    expect(onDeny).not.toHaveBeenCalled();
  });

  it("renders honest non-error missing API key card with Open Settings and Continue Local callbacks", () => {
    const onOpenSettings = vi.fn();
    const onContinueLocal = vi.fn();
    const prompt = makeMissingKeyPrompt();

    render(
      <HeavyBrainConsentCard
        prompt={prompt}
        onOpenSettings={onOpenSettings}
        onContinueLocal={onContinueLocal}
      />
    );

    const card = screen.getByTestId("heavy-brain-missing-key-card");
    expect(card).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(card).toHaveTextContent(prompt.settings_hint!);

    fireEvent.click(screen.getByTestId("heavy-brain-open-settings-button"));
    expect(onOpenSettings).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId("heavy-brain-continue-local-button"));
    expect(onContinueLocal).toHaveBeenCalledTimes(1);
  });
});

describe("OrbHudStage Heavy Brain integration", () => {
  it("renders heavy-brain-toggle near the Orb with aria-pressed state and docks consent card in HUD", () => {
    const onToggle = vi.fn();
    const { rerender } = render(
      <OrbHudStage
        orb={<AetherOrb state="idle" label="Gotowy" heavyBrainActive={false} />}
        heavyBrainEnabled={false}
        heavyBrainAvailable={true}
        heavyBrainModel="gemini-2.5-flash"
        onToggleHeavyBrain={onToggle}
      />
    );

    const toggle = screen.getByTestId("heavy-brain-toggle");
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    expect(screen.queryByTestId("orb-heavy-brain-halo")).not.toBeInTheDocument();

    fireEvent.click(toggle);
    expect(onToggle).toHaveBeenCalledTimes(1);

    rerender(
      <OrbHudStage
        orb={<AetherOrb state="awaiting_approval" label="Oczekiwanie na zgodę" heavyBrainActive={true} />}
        heavyBrainEnabled={true}
        heavyBrainAvailable={true}
        heavyBrainModel="gemini-2.5-flash"
        onToggleHeavyBrain={onToggle}
        heavyBrainTile={
          <HeavyBrainConsentCard
            prompt={makeConsentPrompt()}
            onOpenSettings={vi.fn()}
            onContinueLocal={vi.fn()}
          />
        }
      />
    );

    expect(screen.getByTestId("heavy-brain-toggle")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("orb-heavy-brain-halo")).toBeInTheDocument();
    expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Oczekiwanie na zgodę");
    const hbSlot = screen.getByTestId("orb-hud-heavy-brain-slot");
    expect(within(hbSlot).getByTestId("heavy-brain-consent-card")).toBeInTheDocument();
  });
});

describe("App Heavy Brain end-to-end HUD flows", () => {
  it("shows honest missing-API-key prompt on toggle click when unconfigured and navigates to Settings on button click", async () => {
    const transport = makeAppTransport();
    render(<App transport={transport} pollIntervalMs={60_000} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const toggle = screen.getByTestId("heavy-brain-toggle");
    expect(toggle).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(toggle);

    const missingCard = await screen.findByTestId("heavy-brain-missing-key-card");
    expect(missingCard).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(toggle).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(screen.getByTestId("heavy-brain-open-settings-button"));

    expect(await screen.findByTestId("cloud-ai-settings-card")).toBeInTheDocument();
  });

  it("handles heavy_brain_unavailable response by allowing user to continue locally with forceLocal: true", async () => {
    const routeCommand = vi
      .fn()
      .mockResolvedValueOnce({
        action: "heavy_brain_unavailable",
        message: "Tryb Heavy Brain wymaga klucza Gemini API.",
        heavy_brain: makeMissingKeyPrompt(),
      })
      .mockResolvedValueOnce({
        route: "task",
        reason: "local_forced",
      });

    const transport = makeAppTransport({ routeCommand });
    render(<App transport={transport} pollIntervalMs={60_000} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Zaplanuj analizę repozytorium krok po kroku" } });
    fireEvent.submit(input.closest("form")!);

    expect(await screen.findByTestId("heavy-brain-missing-key-card")).toBeInTheDocument();
    expect(transport.createTask).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("heavy-brain-continue-local-button"));

    await waitFor(() => {
      expect(routeCommand).toHaveBeenLastCalledWith(
        "Zaplanuj analizę repozytorium krok po kroku",
        { forceLocal: true }
      );
      expect(transport.createTask).toHaveBeenCalledWith(
        "Zaplanuj analizę repozytorium krok po kroku"
      );
    });
  });

  it("routes with heavyBrainRequested, shows R2 consent card, and activates sandbox TaskTile on approval", async () => {
    const routeCommand = vi.fn().mockResolvedValue({
      action: "heavy_brain_consent_required",
      message: "Wymagana zgoda R2.",
      heavy_brain: makeConsentPrompt(),
    });
    const executeHeavyBrain = vi.fn().mockResolvedValue({
      status: "completed",
      mode: "sandbox_script",
      provider: "gemini",
      model: "gemini-2.5-flash",
      task: SANDBOX_APPROVAL_TASK,
      plan_summary: null,
      generated_code: "print('csv')",
      ast_validation: { passed: true, issues: [] },
      local_security_notice: "Wykonanie lokalne wymaga zatwierdzenia.",
      message: "Utworzono lokalne zadanie sandboxa.",
    });

    const transport = makeAppTransport(
      { routeCommand, executeHeavyBrain },
      {
        available: true,
        api_key_configured: true,
        cloud_enabled: true,
        target_provider: "gemini",
        target_model: "gemini-2.5-flash",
        local_model: "qwen2.5:3b",
        risk_level: "R2",
      }
    );

    render(<App transport={transport} pollIntervalMs={60_000} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const toggle = screen.getByTestId("heavy-brain-toggle");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "true");

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Napisz skrypt Python liczący pliki CSV" } });
    fireEvent.submit(input.closest("form")!);

    expect(await screen.findByTestId("heavy-brain-consent-card")).toBeInTheDocument();
    expect(routeCommand).toHaveBeenCalledWith("Napisz skrypt Python liczący pliki CSV", {
      heavyBrainRequested: true,
    });
    expect(executeHeavyBrain).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("heavy-brain-approve-button"));

    await waitFor(() => {
      expect(executeHeavyBrain).toHaveBeenCalledWith("consent-hb-1", true);
      expect(screen.getByTestId("main-task-tile")).toBeInTheDocument();
      expect(screen.getByTestId("sandbox-code-preview")).toBeInTheDocument();
    });
  });

  it("displays honest AST rejection notice and handles consent denial cleanly without sending to Gemini", async () => {
    const routeCommand = vi.fn().mockResolvedValue({
      action: "heavy_brain_consent_required",
      message: "Wymagana zgoda R2.",
      heavy_brain: makeConsentPrompt({ consent_id: "consent-ast-1" }),
    });
    const executeHeavyBrain = vi
      .fn()
      .mockResolvedValueOnce({
        status: "ast_rejected",
        mode: "sandbox_script",
        provider: "gemini",
        model: "gemini-2.5-flash",
        task: null,
        plan_summary: null,
        generated_code: "import socket",
        ast_validation: {
          passed: false,
          issues: [{ code: "FORBIDDEN_IMPORT", message: "Import 'socket' jest zabroniony." }],
        },
        local_security_notice: "Kod został zablokowany lokalnie i nigdy nie uruchomiony.",
        message: "Wygenerowany skrypt nie przeszedł lokalnej walidacji AST.",
      })
      .mockResolvedValueOnce({
        status: "denied",
        mode: null,
        provider: "gemini",
        model: null,
        task: null,
        plan_summary: null,
        generated_code: null,
        ast_validation: null,
        local_security_notice: "Żadne dane nie zostały wysłane poza 127.0.0.1.",
        message: "Anulowano wysłanie do Gemini API.",
      });

    const transport = makeAppTransport(
      { routeCommand, executeHeavyBrain },
      {
        available: true,
        api_key_configured: true,
        cloud_enabled: true,
        target_provider: "gemini",
        target_model: "gemini-2.5-flash",
        local_model: "qwen2.5:3b",
        risk_level: "R2",
      }
    );

    render(<App transport={transport} pollIntervalMs={60_000} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Wygeneruj skrypt" } });
    fireEvent.submit(input.closest("form")!);

    expect(await screen.findByTestId("heavy-brain-consent-card")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("heavy-brain-approve-button"));

    const notice = await screen.findByTestId("heavy-brain-notice");
    expect(notice).toHaveTextContent("Wygenerowany skrypt nie przeszedł lokalnej walidacji AST.");
    expect(within(notice).getByTestId("heavy-brain-ast-issues")).toHaveTextContent(
      "[FORBIDDEN_IMPORT] Import 'socket' jest zabroniony."
    );
    expect(screen.queryByTestId("main-task-tile")).not.toBeInTheDocument();

    // Trigger consent again and click Deny
    fireEvent.change(input, { target: { value: "Wygeneruj drugi skrypt" } });
    fireEvent.submit(input.closest("form")!);

    expect(await screen.findByTestId("heavy-brain-consent-card")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("heavy-brain-deny-button"));

    await waitFor(() => {
      expect(executeHeavyBrain).toHaveBeenLastCalledWith("consent-ast-1", false);
      expect(screen.queryByTestId("heavy-brain-consent-card")).not.toBeInTheDocument();
      expect(screen.getByTestId("heavy-brain-notice")).toHaveTextContent(
        "Anulowano wysłanie do Gemini API."
      );
    });
  });
});
