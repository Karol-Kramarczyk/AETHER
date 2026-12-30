import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AetherTransport } from "../../services/apiClient";
import type {
  ExtensionCatalogItem,
  ExtensionInstallPreview,
  InstalledExtensionRecord,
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
});
