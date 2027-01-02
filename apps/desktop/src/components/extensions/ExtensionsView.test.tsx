import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AetherTransport } from "../../services/apiClient";
import type {
  ExtensionCatalogItem,
  ExtensionInstallPreview,
  InstalledExtensionRecord,
  XPStats,
} from "../../types/system";
import { ExtensionsView } from "./ExtensionsView";
import { SandboxHtmlHost } from "./SandboxHtmlHost";

const CATALOG_ITEMS: ExtensionCatalogItem[] = [
  {
    id: "reflex-pulse",
    name: "Test refleksu",
    version: "1.0.0",
    category: "hobby",
    description: "Mini-rozszerzenie sandbox_html",
    min_aether_version: "1.0.0",
    max_risk: "R0",
    permissions: [],
    host_services: [],
    python_deps: [],
    python_deps_size_mb: 0,
    ui_mode: "sandbox_html",
    entry_backend: null,
    entry_ui: "ui/index.html",
    heavy: false,
    heavy_label: null,
    sha256: "a".repeat(64),
    size_bytes: 2048,
    installable: true,
    source: "local-repo",
    installed: false,
    installed_version: null,
    enabled: false,
    update_available: false,
    required_consent: "R2",
  },
  {
    id: "aether-space",
    name: "AetherSpace (AR)",
    version: "1.0.0",
    category: "ai_media",
    description: "Scena AR z kamerą na CPU",
    min_aether_version: "1.0.0",
    max_risk: "R1",
    permissions: ["os_control"],
    host_services: [],
    python_deps: ["mediapipe>=1.5,<2.0"],
    python_deps_size_mb: 145,
    ui_mode: "builtin_lazy",
    entry_backend: null,
    entry_ui: null,
    heavy: true,
    heavy_label: "Wymaga mediapipe",
    sha256: null,
    size_bytes: 0,
    installable: false,
    source: "local-repo",
    installed: false,
    installed_version: null,
    enabled: false,
    update_available: false,
    required_consent: "R3",
  },
];

const PREVIEW: ExtensionInstallPreview = {
  extension_id: "reflex-pulse",
  name: "Test refleksu",
  version: "1.0.0",
  category: "hobby",
  description: "Mini-rozszerzenie sandbox_html",
  max_risk: "R0",
  required_consent: "R2",
  permissions: [],
  host_services: [],
  python_deps: [],
  python_deps_size_mb: 0,
  ui_mode: "sandbox_html",
  heavy: false,
  heavy_label: null,
  sha256: "a".repeat(64),
  size_bytes: 2048,
  source: "local-repo",
  warnings: [],
};

describe("ExtensionsView", () => {
  it("filters Store catalog, opens Permission Card modal, installs, launches sandbox_html, and uninstalls", async () => {
    let installedList: InstalledExtensionRecord[] = [];
    const transport = {
      getExtensionCatalog: vi.fn(async () => ({
        extensions: CATALOG_ITEMS.map((item) => ({
          ...item,
          installed: installedList.some((x) => x.id === item.id),
        })),
        total: CATALOG_ITEMS.length,
        offline_mode: true,
        source_errors: [],
      })),
      getInstalledExtensions: vi.fn(async () => ({
        extensions: installedList,
        total: installedList.length,
        enabled_count: installedList.filter((x) => x.enabled).length,
      })),
      listExtensionSources: vi.fn(async () => ({
        sources: [
          {
            id: "local-repo",
            name: "Katalog lokalny AETHER (offline)",
            kind: "local" as const,
            url: "/catalog/catalog.json",
            enabled: true,
            builtin: true,
            created_at: "",
          },
        ],
      })),
      previewExtensionInstall: vi.fn(async () => ({ stage: "preview" as const, preview: PREVIEW })),
      confirmExtensionInstall: vi.fn(async () => {
        const rec: InstalledExtensionRecord = {
          id: "reflex-pulse",
          name: "Test refleksu",
          description: "Mini-rozszerzenie sandbox_html",
          category: "hobby",
          version: "1.0.0",
          status: "enabled",
          enabled: true,
          installed_at: "2026-12-30T00:00:00Z",
          source: "local-repo",
          sha256: "a".repeat(64),
          install_path: "/ext/reflex-pulse/1.0.0",
          granted_permissions: [],
          venv_path: null,
          error_message: null,
          ui_mode: "sandbox_html",
          max_risk: "R0",
          entry_backend: null,
          entry_ui: "ui/index.html",
          heavy: false,
          heavy_label: null,
          python_deps: [],
          update_available: false,
          latest_version: "1.0.0",
        };
        installedList = [rec];
        return { stage: "installed" as const, extension: rec };
      }),
      getExtensionSandboxUI: vi.fn(async () => ({
        id: "reflex-pulse",
        name: "Test refleksu",
        version: "1.0.0",
        ui_mode: "sandbox_html" as const,
        html: "<h1>Test refleksu</h1>",
      })),
      uninstallExtension: vi.fn(async () => {
        installedList = [];
        return { id: "reflex-pulse", uninstalled: true, keep_data: false };
      }),
    } as unknown as AetherTransport;

    render(<ExtensionsView transport={transport} />);

    // Switch to Sklep tab
    fireEvent.click(screen.getByTestId("extensions-tab-store"));
    expect(await screen.findByTestId("store-card-reflex-pulse")).toBeInTheDocument();
    expect(screen.getByTestId("store-heavy-aether-space")).toHaveTextContent("Ciężkie");

    // Filter by search
    fireEvent.change(screen.getByTestId("store-search-input"), { target: { value: "refleks" } });
    expect(screen.getByTestId("store-card-reflex-pulse")).toBeInTheDocument();
    expect(screen.queryByTestId("store-card-aether-space")).not.toBeInTheDocument();

    // Open Permission Card modal
    fireEvent.click(screen.getByTestId("store-install-btn-reflex-pulse"));
    expect(await screen.findByTestId("install-permission-modal")).toBeInTheDocument();
    expect(screen.getByTestId("install-preview-sha256")).toHaveTextContent("a".repeat(64));

    // Confirm install -> switches to Zainstalowane
    fireEvent.click(screen.getByTestId("install-confirm-btn"));
    expect(await screen.findByTestId("installed-ext-reflex-pulse")).toBeInTheDocument();

    // Open sandbox_html UI
    fireEvent.click(screen.getByTestId("installed-ext-open-reflex-pulse"));
    const iframe = await screen.findByTestId("sandbox-iframe-reflex-pulse");
    expect(iframe).toHaveAttribute("sandbox", "allow-scripts");

    // Uninstall
    fireEvent.click(screen.getByTestId("installed-ext-uninstall-reflex-pulse"));
    fireEvent.click(screen.getByTestId("uninstall-confirm-btn-reflex-pulse"));
    await waitFor(() => {
      expect(screen.queryByTestId("installed-ext-reflex-pulse")).not.toBeInTheDocument();
    });
    expect(window.localStorage.length).toBe(0);
  });

  it("opens an enabled extension chosen from the palette or the Orb once", async () => {
    const trainer = {
      ...CATALOG_ITEMS[0],
      id: "cfop-trainer",
      name: "Trener kostki 3x3x3 (CFOP)",
      status: "enabled",
      enabled: true,
      installed_at: "2026-12-31T00:00:00Z",
      install_path: "/ext/cfop-trainer/1.0.0",
      granted_permissions: [],
      venv_path: null,
      error_message: null,
      latest_version: "1.0.0",
    } as unknown as InstalledExtensionRecord;
    const transport = {
      getExtensionCatalog: vi.fn(async () => ({ extensions: [], total: 0, offline_mode: true, source_errors: [] })),
      getInstalledExtensions: vi.fn(async () => ({ extensions: [trainer], total: 1, enabled_count: 1 })),
      listExtensionSources: vi.fn(async () => ({ sources: [] })),
      getExtensionSandboxUI: vi.fn(async () => ({
        id: "cfop-trainer",
        name: trainer.name,
        version: "1.0.0",
        ui_mode: "sandbox_html" as const,
        html: "<h1>Trener</h1>",
      })),
    } as unknown as AetherTransport;
    const onExtensionOpened = vi.fn();
    render(
      <ExtensionsView transport={transport} openExtensionId="cfop-trainer" onExtensionOpened={onExtensionOpened} />
    );
    expect(await screen.findByTestId("sandbox-iframe-cfop-trainer")).toHaveAttribute("sandbox", "allow-scripts");
    expect(onExtensionOpened).toHaveBeenCalled();
    expect(transport.getExtensionSandboxUI).toHaveBeenCalledTimes(1);
  });

  it("supports Store multi-select, Select All on filtered items, R3 escalation, and resilient partial batch install", async () => {
    const batchCatalog: ExtensionCatalogItem[] = [
      CATALOG_ITEMS[0], // reflex-pulse (R0 -> R2 consent)
      {
        ...CATALOG_ITEMS[0],
        id: "dev-monitor",
        name: "Porty & Procesy",
        category: "dev",
        max_risk: "R3",
        permissions: ["os_control", "subprocess"],
        required_consent: "R3",
        size_bytes: 6500,
      },
      {
        ...CATALOG_ITEMS[0],
        id: "offline-inspector",
        name: "Inspektor Offline",
        category: "dev",
        max_risk: "R0",
        permissions: [],
        required_consent: "R2",
        size_bytes: 4800,
      },
    ];
    const installedList: InstalledExtensionRecord[] = [];
    const confirmMock = vi.fn(async (payload: { extension_id: string }) => {
      if (payload.extension_id === "dev-monitor") {
        throw new Error("Symulowany błąd jednej paczki");
      }
      const item = batchCatalog.find((x) => x.id === payload.extension_id)!;
      const rec: InstalledExtensionRecord = {
        id: item.id,
        name: item.name,
        description: item.description,
        category: item.category,
        version: item.version,
        status: "enabled",
        enabled: true,
        installed_at: "2026-12-30T00:00:00Z",
        source: "local-repo",
        sha256: "a".repeat(64),
        install_path: `/ext/${item.id}/1.0.0`,
        granted_permissions: item.permissions,
        venv_path: null,
        error_message: null,
        ui_mode: item.ui_mode,
        max_risk: item.max_risk,
        entry_backend: null,
        entry_ui: "ui/index.html",
        heavy: false,
        heavy_label: null,
        python_deps: [],
        update_available: false,
        latest_version: "1.0.0",
      };
      installedList.push(rec);
      return { stage: "installed" as const, extension: rec };
    });

    const onExtensionsChanged = vi.fn();
    const transport = {
      getExtensionCatalog: vi.fn(async () => ({
        extensions: batchCatalog.map((item) => ({
          ...item,
          installed: installedList.some((x) => x.id === item.id),
        })),
        total: batchCatalog.length,
        offline_mode: true,
        source_errors: [],
      })),
      getInstalledExtensions: vi.fn(async () => ({
        extensions: [...installedList],
        total: installedList.length,
        enabled_count: installedList.filter((x) => x.enabled).length,
      })),
      listExtensionSources: vi.fn(async () => ({ sources: [] })),
      confirmExtensionInstall: confirmMock,
    } as unknown as AetherTransport;

    render(<ExtensionsView transport={transport} onExtensionsChanged={onExtensionsChanged} />);
    fireEvent.click(screen.getByTestId("extensions-tab-store"));
    expect(await screen.findByTestId("store-card-dev-monitor")).toBeInTheDocument();

    // Filter to "dev" category -> only dev-monitor and offline-inspector visible
    fireEvent.click(screen.getByTestId("store-cat-dev"));
    fireEvent.click(screen.getByTestId("store-select-all-btn"));
    expect(screen.getByTestId("store-selected-count")).toHaveTextContent("Zaznaczono: 2");
    expect(screen.getByTestId("store-batch-consent-badge")).toHaveTextContent("R3");

    // Open Batch Permission Card -> escalated to R3
    fireEvent.click(screen.getByTestId("store-batch-install-btn"));
    expect(await screen.findByTestId("batch-permission-modal")).toBeInTheDocument();
    expect(screen.getByTestId("batch-modal-risk")).toHaveTextContent("R3");

    // Confirm batch install: dev-monitor fails, offline-inspector still installs cleanly!
    fireEvent.click(screen.getByTestId("batch-install-confirm-btn"));
    const summary = await screen.findByTestId("batch-install-summary");
    expect(summary).toHaveTextContent("zainstalowano 1, nieudane 1");
    expect(summary).toHaveTextContent("Inspektor Offline");
    expect(summary).toHaveTextContent("Symulowany błąd jednej paczki");
    expect(confirmMock).toHaveBeenCalledTimes(2);
    expect(onExtensionsChanged).toHaveBeenLastCalledWith({ total: 1, enabled: 1, enabledIds: ["offline-inspector"] });
    expect(window.localStorage.length).toBe(0);
  });
});

describe("SandboxHtmlHost", () => {
  it("renders iframe with sandbox=allow-scripts only and ignores messages from foreign sources", () => {
    render(
      <SandboxHtmlHost
        extensionId="reflex-pulse"
        name="Test refleksu"
        version="1.0.0"
        html="<p>hello</p>"
      />
    );
    const iframe = screen.getByTestId("sandbox-iframe-reflex-pulse");
    expect(iframe).toHaveAttribute("sandbox", "allow-scripts");
    // Foreign window postMessage must be ignored
    window.dispatchEvent(
      new MessageEvent("message", {
        data: { type: "aether:ext:notify", extensionId: "reflex-pulse", payload: { message: "spoofed" } },
      })
    );
    expect(screen.queryByTestId("sandbox-last-notice")).not.toBeInTheDocument();
  });

  it("asks before a host action, shows AETHER's own description and never forwards undeclared actions", async () => {
    const runHostAction = vi.fn().mockResolvedValue({ action: "run_steps", result: { sound: null }, task: { id: "t1" } });
    const previewHostAction = vi.fn().mockResolvedValue({
      action: "run_steps",
      risk: "R3",
      steps: [{ title: "Zamknij program: gra.exe", risk: "R3" }],
    });
    const onTaskStarted = vi.fn();
    render(
      <SandboxHtmlHost
        extensionId="ultra-macro-studio"
        name="Studio Makr"
        version="1.0.0"
        html="<html><head></head><body></body></html>"
        transport={{ runHostAction, previewHostAction } as unknown as AetherTransport}
        onTaskStarted={onTaskStarted}
      />
    );
    const frame = screen.getByTestId("sandbox-iframe-ultra-macro-studio") as HTMLIFrameElement;
    expect(frame.getAttribute("srcdoc")).toContain("default-src 'none'");
    const ask = (action: string) =>
      act(() => {
        window.dispatchEvent(
          new MessageEvent("message", {
            source: frame.contentWindow,
            data: { type: "aether:ext:host_action", extensionId: "ultra-macro-studio", requestId: 1, payload: { action, args: { a: 1 } } },
          })
        );
      });
    ask("knowledge_graph");
    ask("orb_style");
    expect(previewHostAction).not.toHaveBeenCalled();
    ask("run_steps");
    expect(await screen.findByTestId("host-action-steps")).toHaveTextContent("Zamknij program: gra.exe");
    expect(runHostAction).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("host-action-confirm"));
    await waitFor(() => expect(onTaskStarted).toHaveBeenCalledWith({ id: "t1" }));
    expect(runHostAction).toHaveBeenCalledWith("ultra-macro-studio", "run_steps", { a: 1 }, "R3");
  });
});

describe("Ultra shelf", () => {
  const ultra = {
    ...CATALOG_ITEMS[0], id: "ultra-orb-forge", name: "Kuźnia Orba", xp_cost: 200, unlocked: false, installed: false, installable: true,
  };
  const stats = (available: number): XPStats => ({
    xp: 250, xp_total: 250, xp_spent: 250 - available, xp_available: available, level: 3, next_level_xp: 300, level_progress: 50,
    streak_days: 1, last_active_day: null, counts: {}, history: [{ kind: "earned", source: "brief", points: 10, at: 1 }],
  });
  const show = async (available: number, unlockExtension = vi.fn()) => {
    const transport = {
      getExtensionCatalog: vi.fn().mockResolvedValue({ extensions: [ultra], total: 1, offline_mode: true, source_errors: [] }),
      getInstalledExtensions: vi.fn().mockResolvedValue({ extensions: [], total: 0, enabled_count: 0 }),
      unlockExtension,
    } as unknown as AetherTransport;
    const onXPChanged = vi.fn();
    render(<ExtensionsView transport={transport} xpStats={stats(available)} onXPChanged={onXPChanged} />);
    fireEvent.click(screen.getByTestId("extensions-tab-store"));
    fireEvent.click(screen.getByTestId("store-cat-ultra"));
    await screen.findByTestId("store-card-ultra-orb-forge");
    return onXPChanged;
  };

  it("cannot be installed or selected before it is unlocked", async () => {
    await show(50);
    expect(screen.getByTestId("xp-available")).toHaveTextContent("50 XP");
    expect(screen.getByTestId("store-unlock-btn-ultra-orb-forge")).toBeDisabled();
    expect(screen.getByText("Brakuje 150 XP")).toBeInTheDocument();
    expect(screen.queryByTestId("store-install-btn-ultra-orb-forge")).not.toBeInTheDocument();
    expect(screen.queryByTestId("store-checkbox-ultra-orb-forge")).not.toBeInTheDocument();
    expect(screen.getByTestId("xp-history")).toHaveTextContent("Raport dnia (/brief)+10");
  });

  it("spends XP with one click and reports the new balance", async () => {
    const after = stats(50);
    const unlock = vi.fn().mockResolvedValue(after);
    const onXPChanged = await show(250, unlock);
    fireEvent.click(screen.getByTestId("store-unlock-btn-ultra-orb-forge"));
    await waitFor(() => expect(onXPChanged).toHaveBeenCalledWith(after));
    expect(unlock).toHaveBeenCalledWith("ultra-orb-forge");
  });
});
