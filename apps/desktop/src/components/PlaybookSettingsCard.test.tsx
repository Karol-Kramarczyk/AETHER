import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import {
  ApiClientError,
  createPlaybook,
  deletePlaybook,
  getPlaybooks,
  httpTransport,
  type AetherTransport,
} from "../services/apiClient";
import type {
  AIStatusResponse,
  DiagnosticsResponse,
  PermissionsStatusResponse,
  PlaybookItem,
  PlaybookListResponse,
  StatusResponse,
} from "../types/system";
import { PlaybookSettingsCard } from "./PlaybookSettingsCard";

const SAMPLE_PLAYBOOKS: PlaybookItem[] = [
  {
    id: "pb-1",
    trigger_pattern: "uruchom testy backendu python",
    steps: [
      "Sprawdź aktywne środowisko .venv (Python 3.13)",
      "Uruchom .venv/bin/pytest -q w katalogu backend",
      "Zwróć podsumowanie wyników i błędów",
    ],
    avoid_errors: "Nie używaj globalnego pythona ani shell=True; zawsze wskazuj katalog roboczy.",
    success_count: 4,
    created_at: "2026-12-06T20:00:00Z",
    updated_at: "2026-12-07T08:30:00Z",
  },
  {
    id: "pb-2",
    trigger_pattern: "sprawdź status repozytorium git",
    steps: [
      "Wywołaj narzędzie git.status",
      "Wypisz gałąź oraz zmodyfikowane pliki",
    ],
    avoid_errors: "",
    success_count: 2,
    created_at: "2026-12-06T19:00:00Z",
    updated_at: "2026-12-07T07:15:00Z",
  },
];

const BASE_STATUS: StatusResponse = {
  status: "online",
  orb_state: "idle",
  version: "1.2.0",
  host: "127.0.0.1",
  port: 8765,
  session_id: "sess-pb-1",
  uptime_seconds: 15,
  database: {
    db_path: "C:\\Users\\Test\\AppData\\Local\\AETHER\\data\\aether.db",
    exists: true,
    sqlite_version: "3.50.4",
    schema_version: 7,
    session_count: 1,
    event_count: 3,
    task_count: 2,
    message_count: 0,
  },
  recent_events: [],
};

const BASE_DIAGNOSTICS: DiagnosticsResponse = {
  collected_at: "2026-12-07T09:00:00Z",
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

function makePlaybooksAppTransport(overrides: Partial<AetherTransport> = {}): AetherTransport {
  return {
    getHealth: vi.fn().mockResolvedValue({ status: "ok", service: "aether-backend", version: "1.2.0" }),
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
    getPlaybooks: vi.fn().mockResolvedValue({
      playbooks: SAMPLE_PLAYBOOKS,
      total: SAMPLE_PLAYBOOKS.length,
    }),
    deletePlaybook: vi.fn().mockImplementation(async (id: string) => ({ deleted: true, id })),
    getSessionRecovery: vi.fn().mockResolvedValue({ recoverable_task: null, environment_check: null }),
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
    ...overrides,
  };
}

describe("PlaybookSettingsCard", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders saved playbooks with trigger pattern, numbered steps, avoid_errors note/badge, success_count, and updated_at", () => {
    const onDelete = vi.fn();
    render(
      <PlaybookSettingsCard
        playbooksData={{ playbooks: SAMPLE_PLAYBOOKS, total: 2 }}
        onDelete={onDelete}
      />
    );

    const card = screen.getByTestId("playbooks-settings-card");
    expect(card).toHaveTextContent("Playbooks · Pamięć Proceduralna (2)");

    const first = within(card).getByTestId("playbook-item-pb-1");
    expect(within(first).getByTestId("playbook-trigger-pb-1")).toHaveTextContent(
      "uruchom testy backendu python"
    );
    expect(within(first).getByTestId("playbook-success-count-pb-1")).toHaveTextContent("Sukcesy: 4");
    expect(within(first).getByTestId("playbook-avoid-badge-pb-1")).toHaveTextContent("Unikaj błędów");
    expect(within(first).getByTestId("playbook-avoid-errors-pb-1")).toHaveTextContent(
      "Nie używaj globalnego pythona ani shell=True; zawsze wskazuj katalog roboczy."
    );

    const stepsList = within(first).getByTestId("playbook-steps-pb-1");
    expect(stepsList.tagName).toBe("OL");
    const stepItems = within(stepsList).getAllByRole("listitem");
    expect(stepItems).toHaveLength(3);
    expect(stepItems[0]).toHaveTextContent("Sprawdź aktywne środowisko .venv (Python 3.13)");
    expect(stepItems[1]).toHaveTextContent("Uruchom .venv/bin/pytest -q w katalogu backend");
    expect(stepItems[2]).toHaveTextContent("Zwróć podsumowanie wyników i błędów");
    expect(within(first).getByTestId("playbook-meta-pb-1")).toHaveTextContent("Zaktualizowano:");
    expect(within(first).getByTestId("playbook-meta-pb-1")).toHaveTextContent("pb-1");

    // Second playbook has empty avoid_errors: badge and callout note must not render.
    const second = within(card).getByTestId("playbook-item-pb-2");
    expect(within(second).getByTestId("playbook-trigger-pb-2")).toHaveTextContent(
      "sprawdź status repozytorium git"
    );
    expect(within(second).getByTestId("playbook-success-count-pb-2")).toHaveTextContent("Sukcesy: 2");
    expect(within(second).queryByTestId("playbook-avoid-badge-pb-2")).not.toBeInTheDocument();
    expect(within(second).queryByTestId("playbook-avoid-errors-pb-2")).not.toBeInTheDocument();
  });

  it("renders honest empty, loading, and error states", () => {
    const onDelete = vi.fn();
    const { rerender } = render(
      <PlaybookSettingsCard playbooksData={null} loading={true} onDelete={onDelete} />
    );

    expect(screen.getByTestId("playbooks-loading-state")).toHaveTextContent(
      "Ładowanie zapisanych playbooków..."
    );

    rerender(
      <PlaybookSettingsCard
        playbooksData={{ playbooks: [], total: 0 }}
        loading={false}
        onDelete={onDelete}
      />
    );
    expect(screen.getByTestId("playbooks-empty-state")).toHaveTextContent(
      "Brak zapisanych playbooków"
    );

    rerender(
      <PlaybookSettingsCard
        playbooksData={{ playbooks: [], total: 0 }}
        errorMessage="Nie udało się połączyć z endpointem playbooków."
        onDelete={onDelete}
      />
    );
    expect(screen.getByTestId("playbooks-error-banner")).toHaveTextContent(
      "Nie udało się połączyć z endpointem playbooków."
    );
  });

  it("triggers onDelete with playbook id and disables delete button while deleting", () => {
    const onDelete = vi.fn();
    const { rerender } = render(
      <PlaybookSettingsCard
        playbooksData={{ playbooks: SAMPLE_PLAYBOOKS, total: 2 }}
        onDelete={onDelete}
      />
    );

    const deleteBtn = screen.getByTestId("playbook-delete-btn-pb-1");
    expect(deleteBtn).toHaveTextContent("Usuń");
    fireEvent.click(deleteBtn);
    expect(onDelete).toHaveBeenCalledWith("pb-1");

    rerender(
      <PlaybookSettingsCard
        playbooksData={{ playbooks: SAMPLE_PLAYBOOKS, total: 2 }}
        busy={true}
        deletingId="pb-1"
        onDelete={onDelete}
      />
    );
    expect(screen.getByTestId("playbook-delete-btn-pb-1")).toBeDisabled();
    expect(screen.getByTestId("playbook-delete-btn-pb-1")).toHaveTextContent("Usuwanie...");
  });

  it("calls authenticated API client endpoints for getPlaybooks, createPlaybook, and deletePlaybook", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ playbooks: SAMPLE_PLAYBOOKS, total: 2 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(SAMPLE_PLAYBOOKS[0]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ deleted: true, id: "pb-1" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );

    const listed = await getPlaybooks();
    expect(listed.total).toBe(2);
    expect(listed.playbooks[0].id).toBe("pb-1");

    const created = await createPlaybook({
      trigger_pattern: "uruchom testy backendu python",
      steps: ["Krok 1"],
      avoid_errors: "Bez shell=True",
    });
    expect(created.id).toBe("pb-1");

    const deleted = await deletePlaybook("pb-1");
    expect(deleted).toEqual({ deleted: true, id: "pb-1" });

    expect(httpTransport.getPlaybooks).toBe(getPlaybooks);
    expect(httpTransport.createPlaybook).toBe(createPlaybook);
    expect(httpTransport.deletePlaybook).toBe(deletePlaybook);

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/v1/memory/playbooks",
      expect.objectContaining({
        method: "GET",
        credentials: "omit",
        headers: expect.objectContaining({
          Accept: "application/json",
          "X-Aether-UI": "1",
        }),
      })
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/v1/memory/playbooks",
      expect.objectContaining({
        method: "POST",
        credentials: "omit",
        headers: expect.objectContaining({
          "Content-Type": "application/json",
          "X-Aether-UI": "1",
        }),
      })
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "/api/v1/memory/playbooks/pb-1",
      expect.objectContaining({
        method: "DELETE",
        credentials: "omit",
        headers: expect.objectContaining({
          "X-Aether-UI": "1",
        }),
      })
    );
  });

  it("loads playbooks in Settings, deletes a playbook via API transport, and rolls back cleanly on delete error", async () => {
    let currentList: PlaybookListResponse = {
      playbooks: [...SAMPLE_PLAYBOOKS],
      total: SAMPLE_PLAYBOOKS.length,
    };

    const getPlaybooksMock = vi.fn().mockImplementation(async () => ({
      playbooks: [...currentList.playbooks],
      total: currentList.total,
    }));
    const deletePlaybookMock = vi.fn().mockImplementation(async (id: string) => {
      if (id === "pb-2") {
        throw new ApiClientError("Nie można usunąć playbooka pb-2.", 500);
      }
      currentList = {
        playbooks: currentList.playbooks.filter((p) => p.id !== id),
        total: currentList.playbooks.filter((p) => p.id !== id).length,
      };
      return { deleted: true, id };
    });

    const transport = makePlaybooksAppTransport({
      getPlaybooks: getPlaybooksMock,
      deletePlaybook: deletePlaybookMock,
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    const card = await screen.findByTestId("playbooks-settings-card");

    await waitFor(() => {
      expect(within(card).getByTestId("playbook-item-pb-1")).toBeInTheDocument();
      expect(within(card).getByTestId("playbook-item-pb-2")).toBeInTheDocument();
    });

    // Delete first playbook -> succeeds and updates list.
    fireEvent.click(within(card).getByTestId("playbook-delete-btn-pb-1"));

    await waitFor(() => {
      expect(deletePlaybookMock).toHaveBeenCalledWith("pb-1");
      expect(within(card).queryByTestId("playbook-item-pb-1")).not.toBeInTheDocument();
      expect(card).toHaveTextContent("Playbooks · Pamięć Proceduralna (1)");
    });

    // Delete second playbook -> fails -> rolls back item and displays honest error banner.
    fireEvent.click(within(card).getByTestId("playbook-delete-btn-pb-2"));

    await waitFor(() => {
      expect(deletePlaybookMock).toHaveBeenCalledWith("pb-2");
      expect(within(card).getByTestId("playbooks-error-banner")).toHaveTextContent(
        "Nie można usunąć playbooka pb-2."
      );
      expect(within(card).getByTestId("playbook-item-pb-2")).toBeInTheDocument();
    });
  });
});
