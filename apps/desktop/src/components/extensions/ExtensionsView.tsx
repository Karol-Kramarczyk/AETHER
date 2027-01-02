import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import type {
  ExtensionCatalogItem,
  ExtensionInstallPreview,
  ExtensionRiskLevel,
  ExtensionSandboxUIResponse,
  ExtensionSourceRecord,
  InstalledExtensionRecord,
  InstalledExtensionsResponse,
  PluginCandidateListResponse,
  PluginFactoryGeneratePayload,
  PluginListResponse,
  TaskRecord,
  XPSource,
  XPStats,
} from "../../types/system";
import type { SettingsTabId } from "../settings/SettingsSidebar";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON, Switch } from "../settings/ui";
import { SandboxHtmlHost, type OrbStyle } from "./SandboxHtmlHost";
import { UltraUnlock, XPBar } from "./UltraShelf";

const PluginSettingsCard = lazy(async () => ({
  default: (await import("../PluginSettingsCard")).PluginSettingsCard,
}));
const PluginFactoryCard = lazy(async () => ({
  default: (await import("../PluginFactoryCard")).PluginFactoryCard,
}));
const PluginPanel = lazy(async () => ({
  default: (await import("../plugins/PluginPanel")).PluginPanel,
}));

type StoreTab = "installed" | "store";
type StoreCategoryFilter = "all" | "productivity" | "dev" | "hobby" | "heavy" | "ultra";

const STORE_CATEGORIES: Array<{ id: StoreCategoryFilter; label: string }> = [
  { id: "all", label: "Wszystkie" },
  { id: "productivity", label: "Produktywność" },
  { id: "dev", label: "Deweloperskie" },
  { id: "hobby", label: "Hobby & Studio" },
  { id: "heavy", label: "Ciężkie / AI i AR" },
  { id: "ultra", label: "Ultra (XP)" },
];

const canSelect = (item: ExtensionCatalogItem) =>
  item.installable && !item.installed && item.max_risk !== "R4" && item.unlocked !== false;

const PERMISSION_LABELS: Record<string, string> = {
  fs_read: "Odczyt wskazanych plików",
  fs_write: "Zapis plików (wymaga zgody)",
  network: "Dostęp do sieci",
  subprocess: "Uruchamianie podprocesów",
  os_control: "Integracja z systemem / kamerą",
  gpu_optional: "Opcjonalny lokalny serwer GPU (zewnętrzny)",
};

function riskBadgeClass(risk: ExtensionRiskLevel): string {
  if (risk === "R0") return "border-ok/35 bg-ok/10 text-ok-text";
  if (risk === "R1") return "border-info/35 bg-info/10 text-info-text";
  if (risk === "R2") return "border-warn/35 bg-warn/10 text-warn-text";
  return "border-danger/40 bg-danger/12 text-danger-text";
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "wbudowany";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} kB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export interface InstalledSummary {
  total: number;
  enabled: number;
  enabledIds: string[];
}

function summarizeInstalled(res: InstalledExtensionsResponse): InstalledSummary {
  const enabledIds = res.extensions.filter((item) => item.enabled).map((item) => item.id);
  return { total: res.total, enabled: res.enabled_count, enabledIds };
}

export interface ExtensionsViewProps {
  transport?: AetherTransport;
  pluginsData?: PluginListResponse | null;
  pluginCandidatesData?: PluginCandidateListResponse | null;
  updatingPlugins?: boolean;
  loadingPluginCandidates?: boolean;
  generatingPlugin?: boolean;
  pluginFactoryActionId?: string | null;
  pluginFactoryError?: string | null;
  pluginFactoryFeedback?: string | null;
  geminiConfigured?: boolean;
  onTaskStarted?: (task: TaskRecord) => void;
  onSendToChat?: (prompt: string) => void;
  onXPAwarded?: (source: XPSource) => void;
  xpStats?: XPStats | null;
  onXPChanged?: (stats: XPStats) => void;
  orbStyle?: OrbStyle;
  onOrbStyle?: (style: OrbStyle) => void;
  onOpenSettingsTab?: (tab: SettingsTabId) => void;
  onOpenAetherSpace?: () => void;
  onExtensionsChanged?: (summary: InstalledSummary) => void;
  /** Open this installed extension at once, e.g. from the palette or the menu of the Orb. */
  openExtensionId?: string | null;
  onExtensionOpened?: () => void;
  onRefreshPlugins?: () => Promise<void> | void;
  onValidatePlugin?: (pluginId: string) => Promise<void> | void;
  onTestPlugin?: (pluginId: string) => Promise<void> | void;
  onAcceptPlugin?: (pluginId: string) => Promise<void> | void;
  onEnablePlugin?: (pluginId: string) => Promise<void> | void;
  onDisablePlugin?: (pluginId: string) => Promise<void> | void;
  onRevokePlugin?: (pluginId: string) => Promise<void> | void;
  onPreparePlugin?: (pluginId: string) => Promise<void> | void;
  onAcceptAndEnablePlugin?: (pluginId: string) => Promise<void> | void;
  onRefreshPluginCandidates?: () => Promise<void> | void;
  onGeneratePluginCandidate?: (payload: PluginFactoryGeneratePayload) => Promise<boolean | void> | void;
  onInstallPluginCandidate?: (candidateId: string) => Promise<void> | void;
  onRejectPluginCandidate?: (candidateId: string) => Promise<void> | void;
}

export function ExtensionsView({
  transport,
  pluginsData,
  pluginCandidatesData,
  updatingPlugins = false,
  loadingPluginCandidates = false,
  generatingPlugin = false,
  pluginFactoryActionId = null,
  pluginFactoryError = null,
  pluginFactoryFeedback = null,
  geminiConfigured = false,
  onTaskStarted,
  onSendToChat,
  onXPAwarded,
  xpStats = null,
  onXPChanged,
  orbStyle,
  onOrbStyle,
  onOpenSettingsTab,
  onOpenAetherSpace,
  onExtensionsChanged,
  openExtensionId = null,
  onExtensionOpened,
  onRefreshPlugins,
  onValidatePlugin,
  onTestPlugin,
  onAcceptPlugin,
  onEnablePlugin,
  onDisablePlugin,
  onRevokePlugin,
  onPreparePlugin,
  onAcceptAndEnablePlugin,
  onRefreshPluginCandidates,
  onGeneratePluginCandidate,
  onInstallPluginCandidate,
  onRejectPluginCandidate,
}: ExtensionsViewProps) {
  const [tab, setTab] = useState<StoreTab>("installed");
  const [catalog, setCatalog] = useState<ExtensionCatalogItem[]>([]);
  const [installed, setInstalled] = useState<InstalledExtensionRecord[]>([]);
  const [sources, setSources] = useState<ExtensionSourceRecord[]>([]);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<StoreCategoryFilter>("all");
  const [loadingStore, setLoadingStore] = useState(false);
  const [checkingUpdates, setCheckingUpdates] = useState(false);
  const [storeError, setStoreError] = useState<string | null>(null);
  const [storeNotice, setStoreNotice] = useState<string | null>(null);

  // Permission modal state (single)
  const [preview, setPreview] = useState<ExtensionInstallPreview | null>(null);
  const [previewMode, setPreviewMode] = useState<"install" | "update">("install");
  const [acceptDeps, setAcceptDeps] = useState(false);
  const [installProgress, setInstallProgress] = useState<number | null>(null);

  // Multi-select batch install state
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [batchModalOpen, setBatchModalOpen] = useState(false);
  const [batchAcceptDeps, setBatchAcceptDeps] = useState(false);
  const [batchProgress, setBatchProgress] = useState<{ current: number; total: number; name: string } | null>(null);
  const [batchReport, setBatchReport] = useState<{
    succeeded: Array<{ id: string; name: string }>;
    failed: Array<{ id: string; name: string; reason: string }>;
  } | null>(null);

  // Sources panel state
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [newSourceName, setNewSourceName] = useState("");
  const [newSourceUrl, setNewSourceUrl] = useState("");
  const [savingSource, setSavingSource] = useState(false);

  // Uninstall confirmation state
  const [uninstallTarget, setUninstallTarget] = useState<string | null>(null);
  const [keepDataOnUninstall, setKeepDataOnUninstall] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  // Active sandbox_html or builtin_lazy view
  const [activeSandboxUI, setActiveSandboxUI] = useState<ExtensionSandboxUIResponse | null>(null);
  const [activeBuiltinId, setActiveBuiltinId] = useState<string | null>(null);

  const hasStoreApi = Boolean(transport?.getExtensionCatalog && transport?.getInstalledExtensions);

  const loadStoreData = useCallback(
    async (checkRemote = false) => {
      if (!transport?.getExtensionCatalog || !transport?.getInstalledExtensions) {
        return;
      }
      if (checkRemote) {
        setCheckingUpdates(true);
      } else {
        setLoadingStore(true);
      }
      setStoreError(null);
      try {
        const [catRes, instRes] = await Promise.all([
          transport.getExtensionCatalog({ checkRemote }),
          transport.getInstalledExtensions(),
        ]);
        setCatalog(catRes.extensions);
        setInstalled(instRes.extensions);
        onExtensionsChanged?.(summarizeInstalled(instRes));
        if (catRes.source_errors.length > 0) {
          setStoreError(catRes.source_errors.join(" "));
        } else if (checkRemote) {
          setStoreNotice("Sprawdzono katalog rozszerzeń (aktualizacje zaktualizowane).");
        }
        if (transport.listExtensionSources) {
          const srcRes = await transport.listExtensionSources();
          setSources(srcRes.sources);
        }
      } catch (err) {
        setStoreError(err instanceof Error ? err.message : "Nie udało się wczytać Sklepu rozszerzeń.");
      } finally {
        setLoadingStore(false);
        setCheckingUpdates(false);
      }
    },
    [onExtensionsChanged, transport]
  );

  useEffect(() => {
    void loadStoreData(false);
  }, [loadStoreData]);

  const filteredCatalog = useMemo(() => {
    const q = query.trim().toLowerCase();
    return catalog.filter((item) => {
      if (category === "ultra") {
        if (!item.xp_cost) return false;
      } else if (category === "heavy") {
        if (!item.heavy && item.category !== "ai_media") return false;
      } else if (category !== "all" && item.category !== category) {
        return false;
      }
      if (!q) return true;
      const hay = `${item.id} ${item.name} ${item.description} ${item.heavy_label ?? ""}`.toLowerCase();
      return hay.includes(q);
    });
  }, [catalog, category, query]);

  const visibleSelectable = useMemo(
    () => filteredCatalog.filter(canSelect),
    [filteredCatalog]
  );

  const selectedItems = useMemo(
    () => catalog.filter((item) => selectedIds.has(item.id) && canSelect(item)),
    [catalog, selectedIds]
  );

  const allVisibleSelected =
    visibleSelectable.length > 0 && visibleSelectable.every((item) => selectedIds.has(item.id));

  const batchSummary = useMemo(() => {
    const totalArchiveBytes = selectedItems.reduce((acc, item) => acc + (item.size_bytes || 0), 0);
    const totalDepsMb = selectedItems.reduce((acc, item) => acc + (item.python_deps_size_mb || 0), 0);
    const permissions = Array.from(new Set(selectedItems.flatMap((item) => item.permissions)));
    const pythonDeps = Array.from(new Set(selectedItems.flatMap((item) => item.python_deps)));
    const hasR3 = selectedItems.some((item) => item.required_consent === "R3");
    const requiredConsent: "R2" | "R3" = hasR3 ? "R3" : "R2";
    const r2Count = selectedItems.filter((item) => item.required_consent === "R2").length;
    const r3Count = selectedItems.filter((item) => item.required_consent === "R3").length;
    return { totalArchiveBytes, totalDepsMb, permissions, pythonDeps, requiredConsent, r2Count, r3Count };
  }, [selectedItems]);

  const toggleSelectItem = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleSelectAllVisible = () => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allVisibleSelected) {
        visibleSelectable.forEach((item) => next.delete(item.id));
      } else {
        visibleSelectable.forEach((item) => next.add(item.id));
      }
      return next;
    });
  };

  const openBatchPermissionModal = () => {
    if (selectedItems.length === 0) return;
    setStoreError(null);
    setStoreNotice(null);
    setBatchReport(null);
    setBatchAcceptDeps(batchSummary.pythonDeps.length === 0);
    setBatchModalOpen(true);
  };

  const runBatchInstall = async () => {
    if (!transport?.confirmExtensionInstall || selectedItems.length === 0) return;
    const queue = [...selectedItems];
    const succeeded: Array<{ id: string; name: string }> = [];
    const failed: Array<{ id: string; name: string; reason: string }> = [];
    setStoreError(null);

    for (let i = 0; i < queue.length; i += 1) {
      const item = queue[i];
      setBatchProgress({ current: i + 1, total: queue.length, name: item.name });
      try {
        await transport.confirmExtensionInstall({
          extension_id: item.id,
          consent_level: batchSummary.requiredConsent,
          accept_python_deps: item.python_deps.length > 0 ? batchAcceptDeps : false,
        });
        succeeded.push({ id: item.id, name: item.name });
      } catch (err) {
        failed.push({
          id: item.id,
          name: item.name,
          reason: err instanceof Error ? err.message : "Instalacja nie powiodła się.",
        });
      }
    }

    setBatchProgress(null);
    setBatchModalOpen(false);
    setBatchReport({ succeeded, failed });
    setSelectedIds((prev) => {
      const next = new Set(prev);
      succeeded.forEach((s) => next.delete(s.id));
      return next;
    });
    await loadStoreData(false);
    if (failed.length === 0 && succeeded.length > 0) {
      setStoreNotice(`Zainstalowano pomyślnie ${succeeded.length} rozszerzeń.`);
    }
  };

  const unlockUltra = async (item: ExtensionCatalogItem) => {
    if (!transport?.unlockExtension) return;
    setStoreError(null);
    setStoreNotice(null);
    setBusyId(item.id);
    try {
      onXPChanged?.(await transport.unlockExtension(item.id));
      await loadStoreData(false);
      setStoreNotice(`Odblokowano „${item.name}”. Teraz możesz je zainstalować.`);
    } catch (err) {
      setStoreError(err instanceof Error ? err.message : "Nie udało się odblokować rozszerzenia.");
    } finally {
      setBusyId(null);
    }
  };

  // Points earned while another view was open.
  useEffect(() => {
    if (tab === "store" && transport?.getXPStats) {
      transport.getXPStats().then(onXPChanged, () => undefined);
    }
  }, [onXPChanged, tab, transport]);

  const openInstallPreview = async (extensionId: string, mode: "install" | "update" = "install") => {
    if (!transport?.previewExtensionInstall) return;
    setStoreError(null);
    setStoreNotice(null);
    setBusyId(extensionId);
    try {
      const res = await transport.previewExtensionInstall(extensionId);
      setPreview(res.preview);
      setPreviewMode(mode);
      setAcceptDeps(res.preview.python_deps.length === 0);
      setInstallProgress(null);
    } catch (err) {
      setStoreError(err instanceof Error ? err.message : "Nie udało się pobrać karty uprawnień.");
    } finally {
      setBusyId(null);
    }
  };

  const confirmInstallOrUpdate = async () => {
    if (!preview || !transport) return;
    setStoreError(null);
    setInstallProgress(25);
    try {
      if (previewMode === "update" && transport.updateExtension) {
        setInstallProgress(60);
        await transport.updateExtension(preview.extension_id, {
          consent_level: preview.required_consent,
          accept_python_deps: acceptDeps,
        });
        setStoreNotice(`Zaktualizowano rozszerzenie „${preview.name}” do wersji ${preview.version}.`);
      } else if (transport.confirmExtensionInstall) {
        setInstallProgress(60);
        await transport.confirmExtensionInstall({
          extension_id: preview.extension_id,
          consent_level: preview.required_consent,
          accept_python_deps: acceptDeps,
        });
        setStoreNotice(`Zainstalowano rozszerzenie „${preview.name}” (${preview.version}).`);
      }
      setInstallProgress(100);
      await loadStoreData(false);
      setPreview(null);
      setInstallProgress(null);
      setTab("installed");
    } catch (err) {
      setInstallProgress(null);
      setStoreError(err instanceof Error ? err.message : "Instalacja nie powiodła się.");
    }
  };

  const handleToggleExtension = async (ext: InstalledExtensionRecord) => {
    if (!transport?.toggleExtension) return;
    setBusyId(ext.id);
    setStoreError(null);
    try {
      await transport.toggleExtension(ext.id, !ext.enabled);
      if (ext.enabled && activeSandboxUI?.id === ext.id) {
        setActiveSandboxUI(null);
      }
      await loadStoreData(false);
    } catch (err) {
      setStoreError(err instanceof Error ? err.message : "Nie udało się zmienić stanu rozszerzenia.");
    } finally {
      setBusyId(null);
    }
  };

  const handleOpenExtension = async (ext: InstalledExtensionRecord) => {
    setStoreError(null);
    if (ext.ui_mode === "sandbox_html" && transport?.getExtensionSandboxUI) {
      setBusyId(ext.id);
      try {
        const ui = await transport.getExtensionSandboxUI(ext.id);
        setActiveBuiltinId(null);
        setActiveSandboxUI(ui);
      } catch (err) {
        setStoreError(err instanceof Error ? err.message : "Nie udało się otworzyć widoku sandbox_html.");
      } finally {
        setBusyId(null);
      }
      return;
    }
    if (ext.ui_mode === "builtin_lazy") {
      setActiveSandboxUI(null);
      setActiveBuiltinId((prev) => (prev === ext.id ? null : ext.id));
    }
  };

  const openRef = useRef(handleOpenExtension);
  openRef.current = handleOpenExtension;
  useEffect(() => {
    const wanted = openExtensionId ? installed.find((ext) => ext.id === openExtensionId && ext.enabled) : undefined;
    if (wanted) {
      setTab("installed");
      void openRef.current(wanted);
      onExtensionOpened?.();
    }
  }, [installed, onExtensionOpened, openExtensionId]);

  const handleConfirmUninstall = async (extensionId: string) => {
    if (!transport?.uninstallExtension) return;
    setBusyId(extensionId);
    setStoreError(null);
    try {
      await transport.uninstallExtension(extensionId, keepDataOnUninstall);
      if (activeSandboxUI?.id === extensionId) setActiveSandboxUI(null);
      if (activeBuiltinId === extensionId) setActiveBuiltinId(null);
      setUninstallTarget(null);
      setKeepDataOnUninstall(false);
      setStoreNotice(`Odinstalowano rozszerzenie „${extensionId}”.`);
      await loadStoreData(false);
    } catch (err) {
      setStoreError(err instanceof Error ? err.message : "Nie udało się odinstalować rozszerzenia.");
    } finally {
      setBusyId(null);
    }
  };

  const handleAddSource = async () => {
    if (!transport?.addExtensionSource) return;
    setSavingSource(true);
    setStoreError(null);
    try {
      await transport.addExtensionSource(newSourceName, newSourceUrl);
      setNewSourceName("");
      setNewSourceUrl("");
      setStoreNotice("Dodano zdalne źródło katalogu HTTPS.");
      await loadStoreData(false);
    } catch (err) {
      setStoreError(err instanceof Error ? err.message : "Nieprawidłowy adres źródła katalogu.");
    } finally {
      setSavingSource(false);
    }
  };

  const handleRemoveSource = async (sourceId: string) => {
    if (!transport?.removeExtensionSource) return;
    setStoreError(null);
    try {
      await transport.removeExtensionSource(sourceId);
      await loadStoreData(false);
    } catch (err) {
      setStoreError(err instanceof Error ? err.message : "Nie udało się usunąć źródła.");
    }
  };

  const activeBuiltinPlugin = useMemo(
    () => (activeBuiltinId ? pluginsData?.plugins.find((p) => p.id === activeBuiltinId) ?? null : null),
    [activeBuiltinId, pluginsData]
  );

  return (
    <section
      aria-label="Rozszerzenia i Sklep"
      data-testid="extensions-view"
      className="aether-panel-enter flex min-h-0 flex-1 flex-col overflow-y-auto px-4 py-4 sm:px-6"
    >
      <div className="mx-auto w-full max-w-5xl space-y-5">
        {/* Top bar: 2 tabs + offline sources/update action */}
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-edge pb-3">
          <div role="tablist" aria-label="Widok rozszerzeń" className="flex items-center gap-1.5">
            <button
              type="button"
              role="tab"
              aria-selected={tab === "installed"}
              data-testid="extensions-tab-installed"
              onClick={() => setTab("installed")}
              className={`rounded-xl border px-3.5 py-1.5 text-xs font-medium transition ${
                tab === "installed"
                  ? "border-accent/40 bg-accent/15 text-fg"
                  : "border-transparent text-muted lit-tint/5 hover:text-fg"
              }`}
            >
              Zainstalowane
              {installed.length > 0 && (
                <span className="ml-1.5 rounded-full bg-elevated px-1.5 py-0.5 text-[10px] tabular-nums text-accent-text">
                  {installed.length}
                </span>
              )}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "store"}
              data-testid="extensions-tab-store"
              onClick={() => setTab("store")}
              className={`rounded-xl border px-3.5 py-1.5 text-xs font-medium transition ${
                tab === "store"
                  ? "border-accent/40 bg-accent/15 text-fg"
                  : "border-transparent text-muted lit-tint/5 hover:text-fg"
              }`}
            >
              Sklep
              {catalog.length > 0 && (
                <span className="ml-1.5 rounded-full bg-elevated px-1.5 py-0.5 text-[10px] tabular-nums text-muted">
                  {catalog.length}
                </span>
              )}
            </button>
          </div>

          {hasStoreApi && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="store-sources-btn"
                aria-expanded={sourcesOpen}
                onClick={() => setSourcesOpen((prev) => !prev)}
                className={SECONDARY_BUTTON}
              >
                Źródła katalogu
              </button>
              <button
                type="button"
                data-testid="store-check-updates-btn"
                disabled={checkingUpdates}
                onClick={() => void loadStoreData(true)}
                className={SECONDARY_BUTTON}
              >
                {checkingUpdates ? "Sprawdzam…" : "Sprawdź aktualizacje"}
              </button>
            </div>
          )}
        </header>

        {storeError && (
          <p role="alert" data-testid="extensions-error" className="rounded-xl border border-danger/35 bg-danger/10 px-3.5 py-2.5 text-xs text-danger-text">
            {storeError}
          </p>
        )}
        {storeNotice && (
          <p role="status" data-testid="extensions-notice" className="rounded-xl border border-ok/30 bg-ok/10 px-3.5 py-2.5 text-xs text-ok-text">
            {storeNotice}
          </p>
        )}

        {/* Sources drawer (offline-first, optional HTTPS) */}
        {sourcesOpen && hasStoreApi && (
          <section
            data-testid="store-sources-panel"
            aria-label="Źródła katalogu rozszerzeń"
            className="aether-card space-y-3 bg-surface p-4 text-xs"
          >
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-semibold text-fg">Źródła katalogu (tryb offline domyślny)</h3>
              <button type="button" onClick={() => setSourcesOpen(false)} className={SECONDARY_BUTTON}>
                Zamknij
              </button>
            </div>
            <p className="text-muted">
              AETHER nie łączy się w tle ze zdalnymi serwerami. Zdalne indeksy HTTPS są odpytywane wyłącznie po
              kliknięciu „Sprawdź aktualizacje”.
            </p>
            <ul className="space-y-1.5">
              {sources.map((src) => (
                <li
                  key={src.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge bg-elevated px-3 py-2"
                >
                  <div className="min-w-0">
                    <p className="font-medium text-fg">
                      {src.name}{" "}
                      <span className="ml-1 rounded bg-surface px-1.5 py-0.5 text-[10px] uppercase text-muted">
                        {src.kind}
                      </span>
                    </p>
                    <p className="truncate text-[11px] text-muted">{src.url}</p>
                  </div>
                  {!src.builtin && (
                    <button
                      type="button"
                      onClick={() => void handleRemoveSource(src.id)}
                      className={SECONDARY_BUTTON}
                    >
                      Usuń
                    </button>
                  )}
                </li>
              ))}
            </ul>
            <div className="grid gap-2 pt-1 sm:grid-cols-[1fr_2fr_auto]">
              <input
                type="text"
                value={newSourceName}
                onChange={(e) => setNewSourceName(e.target.value)}
                placeholder="Nazwa (np. GitHub Releases)"
                aria-label="Nazwa zdalnego źródła"
                className={FIELD}
              />
              <input
                type="url"
                value={newSourceUrl}
                onChange={(e) => setNewSourceUrl(e.target.value)}
                placeholder="https://example.com/aether/catalog.json"
                aria-label="Adres HTTPS pliku catalog.json"
                className={FIELD}
              />
              <button
                type="button"
                disabled={savingSource || !newSourceName.trim() || !newSourceUrl.trim()}
                onClick={() => void handleAddSource()}
                className={PRIMARY_BUTTON}
              >
                Dodaj HTTPS
              </button>
            </div>
          </section>
        )}

        {/* Active sandbox_html host */}
        {activeSandboxUI && (
          <SandboxHtmlHost
            extensionId={activeSandboxUI.id}
            name={activeSandboxUI.name}
            version={activeSandboxUI.version}
            html={activeSandboxUI.html}
            transport={transport}
            onSendToChat={onSendToChat}
            onXPAwarded={onXPAwarded}
            onTaskStarted={onTaskStarted}
            orbStyle={orbStyle}
            onOrbStyle={onOrbStyle}
            onClose={() => setActiveSandboxUI(null)}
          />
        )}

        {/* Active builtin_lazy panel opened from an installed package */}
        {activeBuiltinPlugin && transport && onTaskStarted && (
          <div className="aether-card bg-surface p-4">
            <Suspense fallback={<p role="status" className="text-xs text-muted">Wczytuję panel…</p>}>
              <PluginPanel
                plugin={activeBuiltinPlugin}
                transport={transport}
                onTask={onTaskStarted}
                onClose={() => setActiveBuiltinId(null)}
              />
            </Suspense>
          </div>
        )}

        {/* TAB 1: ZAINSTALOWANE */}
        {tab === "installed" && (
          <div className="space-y-6">
            {hasStoreApi && (
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-fg">Zainstalowane paczki rozszerzeń</h2>
                    <p className="text-xs text-muted">
                      Izolowane pakiety zainstalowane ze Sklepu z weryfikacją SHA-256 i osobnym środowiskiem.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setTab("store")}
                    className={SECONDARY_BUTTON}
                  >
                    Przeglądaj Sklep
                  </button>
                </div>

                {installed.length === 0 ? (
                  <div
                    data-testid="installed-extensions-empty"
                    className="aether-card bg-surface p-5 text-xs text-muted"
                  >
                    Brak zainstalowanych paczek ze Sklepu. Przejdź do zakładki <strong>Sklep</strong>, aby
                    zainstalować lekkie rozszerzenia (np. Test refleksu, Git Scribe, Wyszukiwarka duplikatów lub
                    Karta powtórek PDF).
                  </div>
                ) : (
                  <div className="grid gap-3 md:grid-cols-2">
                    {installed.map((ext) => (
                      <article
                        key={ext.id}
                        data-testid={`installed-ext-${ext.id}`}
                        className="aether-card flex flex-col gap-3 bg-surface p-4 text-xs"
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <h3 className="truncate text-sm font-medium text-fg">{ext.name}</h3>
                              <span className="rounded bg-elevated px-1.5 py-0.5 text-[10px] tabular-nums text-muted">
                                v{ext.version}
                              </span>
                              <span
                                className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${riskBadgeClass(
                                  ext.max_risk
                                )}`}
                              >
                                {ext.max_risk}
                              </span>
                            </div>
                            <p className="mt-1 text-muted">{ext.description}</p>
                          </div>
                          <Switch
                            checked={ext.enabled}
                            label={`${ext.name}: ${ext.enabled ? "wyłącz" : "włącz"}`}
                            testId={`installed-ext-toggle-${ext.id}`}
                            disabled={busyId === ext.id}
                            onChange={() => void handleToggleExtension(ext)}
                          />
                        </div>

                        <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted">
                          <span className="rounded border border-edge bg-elevated px-2 py-0.5">
                            UI: {ext.ui_mode}
                          </span>
                          {ext.venv_path && (
                            <span
                              data-testid={`installed-ext-venv-${ext.id}`}
                              className="rounded border border-info/30 bg-info/10 px-2 py-0.5 text-info-text"
                            >
                              Izolowane Python deps
                            </span>
                          )}
                          {ext.error_message && (
                            <span className="rounded border border-danger/35 bg-danger/10 px-2 py-0.5 text-danger-text">
                              Błąd: {ext.error_message}
                            </span>
                          )}
                        </div>

                        <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
                          {ext.enabled && (ext.ui_mode === "sandbox_html" || ext.ui_mode === "builtin_lazy") && (
                            <button
                              type="button"
                              data-testid={`installed-ext-open-${ext.id}`}
                              disabled={busyId === ext.id}
                              onClick={() => void handleOpenExtension(ext)}
                              className={PRIMARY_BUTTON}
                            >
                              Otwórz
                            </button>
                          )}
                          {ext.update_available && ext.latest_version && (
                            <button
                              type="button"
                              data-testid={`installed-ext-update-${ext.id}`}
                              disabled={busyId === ext.id}
                              onClick={() => void openInstallPreview(ext.id, "update")}
                              className={SECONDARY_BUTTON}
                            >
                              Aktualizuj do {ext.latest_version}
                            </button>
                          )}
                          <button
                            type="button"
                            data-testid={`installed-ext-uninstall-${ext.id}`}
                            disabled={busyId === ext.id}
                            onClick={() => {
                              setUninstallTarget(ext.id);
                              setKeepDataOnUninstall(false);
                            }}
                            className={SECONDARY_BUTTON}
                          >
                            Odinstaluj
                          </button>
                        </div>

                        {uninstallTarget === ext.id && (
                          <div
                            data-testid={`uninstall-confirm-${ext.id}`}
                            className="space-y-2 rounded-xl border border-danger/30 bg-elevated p-3"
                          >
                            <p className="font-medium text-fg">
                              Usunąć paczkę „{ext.name}” i jej izolowane zależności?
                            </p>
                            <label className="flex cursor-pointer items-center gap-2 text-muted">
                              <input
                                type="checkbox"
                                checked={keepDataOnUninstall}
                                onChange={(e) => setKeepDataOnUninstall(e.target.checked)}
                              />
                              Zachowaj dane użytkownika (folder data/)
                            </label>
                            <div className="flex gap-2">
                              <button
                                type="button"
                                data-testid={`uninstall-confirm-btn-${ext.id}`}
                                disabled={busyId === ext.id}
                                onClick={() => void handleConfirmUninstall(ext.id)}
                                className={PRIMARY_BUTTON}
                              >
                                Potwierdź odinstalowanie
                              </button>
                              <button
                                type="button"
                                onClick={() => setUninstallTarget(null)}
                                className={SECONDARY_BUTTON}
                              >
                                Anuluj
                              </button>
                            </div>
                          </div>
                        )}
                      </article>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Existing lazy built-in plugins & factory */}
            <Suspense fallback={<p role="status" className="text-xs text-muted">Wczytuję moduły…</p>}>
              {onRefreshPlugins &&
                onValidatePlugin &&
                onTestPlugin &&
                onAcceptPlugin &&
                onEnablePlugin &&
                onDisablePlugin &&
                onRevokePlugin && (
                  <PluginSettingsCard
                    pluginsData={pluginsData ?? null}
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
                  candidatesData={pluginCandidatesData ?? null}
                  loading={loadingPluginCandidates}
                  generating={generatingPlugin}
                  actionCandidateId={pluginFactoryActionId}
                  geminiConfigured={geminiConfigured}
                  errorMessage={pluginFactoryError}
                  feedbackMessage={pluginFactoryFeedback}
                  onRefresh={onRefreshPluginCandidates}
                  onGenerate={onGeneratePluginCandidate}
                  onInstall={onInstallPluginCandidate}
                  onReject={onRejectPluginCandidate}
                />
              )}
            </Suspense>
          </div>
        )}

        {/* TAB 2: SKLEP */}
        {tab === "store" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2.5">
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Szukaj rozszerzeń (np. PDF, Git, refleks, XTTS)…"
                aria-label="Szukaj w Sklepie rozszerzeń"
                data-testid="store-search-input"
                className={`${FIELD} min-w-[220px] flex-1`}
              />
              <div role="group" aria-label="Kategorie Sklepu" className="flex flex-wrap gap-1.5">
                {STORE_CATEGORIES.map((cat) => (
                  <button
                    key={cat.id}
                    type="button"
                    data-testid={`store-cat-${cat.id}`}
                    aria-pressed={category === cat.id}
                    onClick={() => setCategory(cat.id)}
                    className={`rounded-xl border px-3 py-1.5 text-xs transition ${
                      category === cat.id
                        ? "border-accent/40 bg-accent/15 font-medium text-fg"
                        : "border-edge bg-surface text-muted hover:text-fg"
                    }`}
                  >
                    {cat.label}
                  </button>
                ))}
              </div>
            </div>

            {xpStats && <XPBar xp={xpStats} names={(id) => catalog.find((item) => item.id === id)?.name ?? id} />}

            {/* Multi-select toolbar */}
            {visibleSelectable.length > 0 && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-edge bg-surface px-3.5 py-2 text-xs">
                <div className="flex items-center gap-3">
                  <button
                    type="button"
                    data-testid="store-select-all-btn"
                    onClick={toggleSelectAllVisible}
                    className={SECONDARY_BUTTON}
                  >
                    {allVisibleSelected ? "Odznacz wszystkie" : "Zaznacz wszystkie"}
                  </button>
                  <span data-testid="store-selected-count" className="text-muted tabular-nums">
                    Zaznaczono: <strong className="text-fg">{selectedItems.length}</strong>
                  </span>
                </div>
                {selectedItems.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setSelectedIds(new Set())}
                    className="text-[11px] text-muted hover:text-fg"
                  >
                    Wyczyść zaznaczenie
                  </button>
                )}
              </div>
            )}

            {/* Compact Smoked Optical Glass batch action bar */}
            {selectedItems.length > 0 && (
              <div
                data-testid="store-batch-bar"
                className="aether-float aether-tile-enter sticky top-2 z-20 flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-2.5 text-xs"
              >
                <div className="flex flex-wrap items-center gap-3">
                  <strong className="text-fg">Zaznaczono: {selectedItems.length}</strong>
                  <span className="text-muted tabular-nums">
                    Rozmiar: {formatBytes(batchSummary.totalArchiveBytes)}
                    {batchSummary.totalDepsMb > 0 ? ` + ~${batchSummary.totalDepsMb.toFixed(1)} MB deps` : ""}
                  </span>
                  <span
                    data-testid="store-batch-consent-badge"
                    className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${riskBadgeClass(
                      batchSummary.requiredConsent
                    )}`}
                  >
                    Najwyższa zgoda: {batchSummary.requiredConsent}
                  </span>
                </div>
                <button
                  type="button"
                  data-testid="store-batch-install-btn"
                  onClick={openBatchPermissionModal}
                  className={PRIMARY_BUTTON}
                >
                  Zainstaluj zaznaczone ({selectedItems.length})
                </button>
              </div>
            )}

            {/* Batch install report */}
            {batchReport && (
              <div
                data-testid="batch-install-summary"
                role="status"
                className="aether-card space-y-2 border border-edge bg-surface p-3.5 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <strong className="text-fg">
                    Podsumowanie instalacji zbiorczej: zainstalowano {batchReport.succeeded.length}, nieudane{" "}
                    {batchReport.failed.length}
                  </strong>
                  <button type="button" onClick={() => setBatchReport(null)} className={SECONDARY_BUTTON}>
                    Zamknij
                  </button>
                </div>
                {batchReport.succeeded.length > 0 && (
                  <p className="text-ok-text">
                    Zainstalowane: {batchReport.succeeded.map((s) => s.name).join(", ")}
                  </p>
                )}
                {batchReport.failed.length > 0 && (
                  <ul className="list-disc space-y-1 pl-4 text-danger-text">
                    {batchReport.failed.map((f) => (
                      <li key={f.id}>
                        <strong>{f.name}:</strong> {f.reason}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            {loadingStore && catalog.length === 0 ? (
              <p role="status" className="text-xs text-muted">
                Wczytuję katalog rozszerzeń…
              </p>
            ) : filteredCatalog.length === 0 ? (
              <p className="aether-card bg-surface p-5 text-xs text-muted">
                Brak rozszerzeń pasujących do wybranych filtrów.
              </p>
            ) : (
              <div className="grid gap-3 md:grid-cols-2">
                {filteredCatalog.map((item) => (
                  <article
                    key={item.id}
                    data-testid={`store-card-${item.id}`}
                    className={`aether-card flex flex-col gap-3 bg-surface p-4 text-xs ${item.xp_cost ? "aether-ultra" : ""}`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex min-w-0 items-start gap-2.5">
                        {item.installable && item.unlocked !== false && (
                          <input
                            type="checkbox"
                            data-testid={`store-checkbox-${item.id}`}
                            aria-label={item.installed ? `${item.name} (zainstalowane)` : `Zaznacz ${item.name}`}
                            checked={item.installed ? true : selectedIds.has(item.id)}
                            disabled={item.installed || item.max_risk === "R4"}
                            onChange={() => toggleSelectItem(item.id)}
                            className="mt-0.5 h-4 w-4 shrink-0 accent-accent disabled:opacity-45"
                          />
                        )}
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <h3 className="truncate text-sm font-medium text-fg">{item.name}</h3>
                            <span className="rounded bg-elevated px-1.5 py-0.5 text-[10px] tabular-nums text-muted">
                              v{item.version}
                            </span>
                            {Boolean(item.xp_cost) && (
                              <span data-testid={`store-ultra-${item.id}`} className="aether-ultra-badge rounded-full px-2 py-0.5 text-[10px] font-medium">
                                Ultra · {item.xp_cost} XP
                              </span>
                            )}
                            {item.installed && (
                              <span
                                data-testid={`store-installed-badge-${item.id}`}
                                className="rounded-full border border-ok/35 bg-ok/10 px-2 py-0.5 text-[10px] font-medium text-ok-text"
                              >
                                Zainstalowane
                              </span>
                            )}
                          </div>
                          <p className="mt-1 leading-relaxed text-muted">{item.description}</p>
                        </div>
                      </div>
                      <span
                        data-testid={`store-risk-${item.id}`}
                        className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${riskBadgeClass(
                          item.max_risk
                        )}`}
                      >
                        {item.max_risk}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                      <span className="rounded border border-edge bg-elevated px-2 py-0.5 text-muted">
                        {formatBytes(item.size_bytes)}
                      </span>
                      <span className="rounded border border-edge bg-elevated px-2 py-0.5 text-muted">
                        {item.ui_mode}
                      </span>
                      {item.heavy && (
                        <span
                          data-testid={`store-heavy-${item.id}`}
                          className="rounded-full border border-warn/40 bg-warn/12 px-2 py-0.5 font-medium text-warn-text"
                        >
                          Ciężkie{item.heavy_label ? ` · ${item.heavy_label}` : ""}
                        </span>
                      )}
                      {item.python_deps.length > 0 && (
                        <span
                          data-testid={`store-pydeps-${item.id}`}
                          className="rounded-full border border-info/35 bg-info/10 px-2 py-0.5 text-info-text"
                        >
                          Wymaga Python deps
                          {item.python_deps_size_mb > 0 ? ` (~${item.python_deps_size_mb} MB)` : ""}
                        </span>
                      )}
                    </div>

                    <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-1">
                      {item.unlocked === false && (
                        <UltraUnlock
                          item={item}
                          available={xpStats?.xp_available ?? 0}
                          busy={busyId === item.id}
                          onUnlock={() => void unlockUltra(item)}
                        />
                      )}
                      <span className="text-[11px] text-muted">
                        {item.installable
                          ? `Zgoda instalacji: ${item.required_consent}`
                          : item.external_bridge
                            ? "Zewnętrzny mostek (0 MB w Core)"
                            : "Moduł opcjonalny (leniwy)"}
                      </span>

                      {item.unlocked === false ? null : item.installable ? (
                        item.installed ? (
                          <div className="flex items-center gap-2">
                            <span className="text-[11px] font-medium text-ok-text">Zainstalowano</span>
                            {item.update_available && (
                              <button
                                type="button"
                                disabled={busyId === item.id}
                                onClick={() => void openInstallPreview(item.id, "update")}
                                className={PRIMARY_BUTTON}
                              >
                                Aktualizuj
                              </button>
                            )}
                          </div>
                        ) : (
                          <button
                            type="button"
                            data-testid={`store-install-btn-${item.id}`}
                            disabled={busyId === item.id}
                            onClick={() => void openInstallPreview(item.id, "install")}
                            className={PRIMARY_BUTTON}
                          >
                            {busyId === item.id ? "Przygotowuję…" : "Zainstaluj"}
                          </button>
                        )
                      ) : item.external_bridge?.settings_tab && onOpenSettingsTab ? (
                        <button
                          type="button"
                          onClick={() => onOpenSettingsTab(item.external_bridge!.settings_tab as SettingsTabId)}
                          className={SECONDARY_BUTTON}
                        >
                          Konfiguruj mostek
                        </button>
                      ) : item.id === "aether-space" && onOpenAetherSpace ? (
                        <button type="button" onClick={onOpenAetherSpace} className={SECONDARY_BUTTON}>
                          Otwórz AetherSpace
                        </button>
                      ) : (
                        <button type="button" onClick={() => setTab("installed")} className={SECONDARY_BUTTON}>
                          Zarządzaj w Zainstalowanych
                        </button>
                      )}
                    </div>
                  </article>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Modal Permission Card before installation/update */}
      {preview && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Karta uprawnień: ${preview.name}`}
          data-testid="install-permission-modal"
          className="aether-scrim fixed inset-0 z-50 flex items-center justify-center p-4"
        >
          <div className="aether-card aether-panel-enter w-full max-w-lg space-y-4 border border-edge-strong bg-solid p-5 text-xs text-fg">
            <header className="flex items-start justify-between gap-3">
              <div>
                <p className="text-[11px] uppercase tracking-wider text-accent-text">
                  Karta uprawnień · Zgoda {preview.required_consent}
                </p>
                <h3 className="mt-0.5 text-base font-semibold text-fg">
                  {previewMode === "update" ? "Aktualizuj" : "Zainstaluj"}: {preview.name}{" "}
                  <span className="text-xs font-normal text-muted">v{preview.version}</span>
                </h3>
              </div>
              <span className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${riskBadgeClass(preview.max_risk)}`}>
                {preview.max_risk}
              </span>
            </header>

            <p className="text-muted">{preview.description}</p>

            <div className="space-y-2 rounded-xl border border-edge bg-surface p-3">
              <p className="font-medium text-fg">Deklarowane dostępy:</p>
              {preview.permissions.length === 0 ? (
                <p className="text-muted">Brak dodatkowych uprawnień (tylko izolowane uruchomienie).</p>
              ) : (
                <ul className="list-disc space-y-1 pl-4 text-fg/85">
                  {preview.permissions.map((perm) => (
                    <li key={perm}>{PERMISSION_LABELS[perm] ?? perm}</li>
                  ))}
                </ul>
              )}
              {preview.python_deps.length > 0 && (
                <div className="mt-2 border-t border-edge pt-2">
                  <p className="font-medium text-info-text">
                    Izolowane zależności Pythona (~{preview.python_deps_size_mb} MB, poza rdzeniem .venv):
                  </p>
                  <p className="mt-0.5 font-mono text-[11px] text-muted">{preview.python_deps.join(", ")}</p>
                  <label className="mt-2 flex cursor-pointer items-center gap-2 text-fg">
                    <input
                      type="checkbox"
                      data-testid="install-accept-pydeps"
                      checked={acceptDeps}
                      onChange={(e) => setAcceptDeps(e.target.checked)}
                    />
                    Wyrażam zgodę (R3) na pobranie i instalację zależności w izolowanym folderze rozszerzenia.
                  </label>
                </div>
              )}
            </div>

            <div className="rounded-xl border border-edge bg-elevated px-3 py-2 text-[11px]">
              <p className="text-muted">Zweryfikowana suma kontrolna SHA-256 ({formatBytes(preview.size_bytes)}):</p>
              <code data-testid="install-preview-sha256" className="break-all font-mono text-[10px] text-accent-text">
                {preview.sha256}
              </code>
            </div>

            {installProgress !== null && (
              <div data-testid="install-progress-bar" className="space-y-1">
                <p className="text-[11px] text-muted">Weryfikacja SHA-256 i instalacja… ({installProgress}%)</p>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                  <div
                    className="h-full bg-accent transition-transform"
                    style={{ transform: `scaleX(${installProgress / 100})`, transformOrigin: "left" }}
                  />
                </div>
              </div>
            )}

            <footer className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                disabled={installProgress !== null}
                onClick={() => setPreview(null)}
                className={SECONDARY_BUTTON}
              >
                Anuluj
              </button>
              <button
                type="button"
                data-testid="install-confirm-btn"
                disabled={installProgress !== null || (preview.python_deps.length > 0 && !acceptDeps)}
                onClick={() => void confirmInstallOrUpdate()}
                className={PRIMARY_BUTTON}
              >
                {installProgress !== null
                  ? "Instaluję…"
                  : `Zatwierdź (${preview.required_consent}) i ${previewMode === "update" ? "aktualizuj" : "zainstaluj"}`}
              </button>
            </footer>
          </div>
        </div>
      )}
      {/* Batch Permission Card Modal */}
      {batchModalOpen && selectedItems.length > 0 && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Zbiorcza Karta uprawnień"
          data-testid="batch-permission-modal"
          className="aether-scrim fixed inset-0 z-50 flex items-center justify-center p-4"
        >
          <div className="aether-card aether-panel-enter max-h-[85vh] w-full max-w-xl space-y-4 overflow-y-auto border border-edge-strong bg-solid p-5 text-xs text-fg">
            <header className="flex items-start justify-between gap-3">
              <div>
                <p className="text-[11px] uppercase tracking-wider text-accent-text">
                  Zbiorcza Karta uprawnień · Wymagana zgoda {batchSummary.requiredConsent}
                </p>
                <h3 className="mt-0.5 text-base font-semibold text-fg">
                  Instalacja {selectedItems.length} rozszerzeń
                </h3>
              </div>
              <span
                data-testid="batch-modal-risk"
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${riskBadgeClass(
                  batchSummary.requiredConsent
                )}`}
              >
                {batchSummary.requiredConsent}
              </span>
            </header>

            <div className="space-y-1.5 rounded-xl border border-edge bg-surface p-3">
              <p className="font-medium text-fg">
                Wybrane paczki (R2: {batchSummary.r2Count}, R3: {batchSummary.r3Count} · R4 zablokowane):
              </p>
              <ul className="max-h-36 space-y-1 overflow-y-auto">
                {selectedItems.map((item) => (
                  <li key={item.id} className="flex items-center justify-between gap-2 text-[11px]">
                    <span className="truncate text-fg">
                      {item.name} <span className="text-muted">v{item.version}</span>
                    </span>
                    <span className="shrink-0 font-mono text-[10px] text-muted">
                      {item.max_risk} · {formatBytes(item.size_bytes)} · SHA-256 {(item.sha256 ?? "").slice(0, 10)}…
                    </span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="space-y-2 rounded-xl border border-edge bg-surface p-3">
              <p className="font-medium text-fg">Połączone uprawnienia wszystkich paczek:</p>
              {batchSummary.permissions.length === 0 ? (
                <p className="text-muted">Brak dodatkowych uprawnień systemowych (wyłącznie izolowane uruchomienie).</p>
              ) : (
                <ul className="list-disc space-y-1 pl-4 text-fg/85">
                  {batchSummary.permissions.map((perm) => (
                    <li key={perm}>{PERMISSION_LABELS[perm] ?? perm}</li>
                  ))}
                </ul>
              )}
              {batchSummary.pythonDeps.length > 0 && (
                <div className="mt-2 border-t border-edge pt-2">
                  <p className="font-medium text-info-text">
                    Łączne izolowane zależności Pythona (~{batchSummary.totalDepsMb.toFixed(1)} MB):
                  </p>
                  <p className="mt-0.5 font-mono text-[11px] text-muted">{batchSummary.pythonDeps.join(", ")}</p>
                  <label className="mt-2 flex cursor-pointer items-center gap-2 text-fg">
                    <input
                      type="checkbox"
                      data-testid="batch-accept-pydeps"
                      checked={batchAcceptDeps}
                      onChange={(e) => setBatchAcceptDeps(e.target.checked)}
                    />
                    Wyrażam zgodę (R3) na instalację izolowanych zależności Pythona poza rdzeniem .venv.
                  </label>
                </div>
              )}
            </div>

            <p className="text-[11px] text-muted">
              Każda paczka przechodzi niezależną weryfikację SHA-256 oraz kontrolę zip-slip przed rozpakowaniem. Błąd jednej paczki nie przerywa pozostałych.
            </p>

            {batchProgress && (
              <div data-testid="batch-install-progress" className="space-y-1.5">
                <p className="text-[11px] text-accent-text tabular-nums">
                  Instaluję {batchProgress.current} / {batchProgress.total}: {batchProgress.name}…
                </p>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                  <div
                    className="h-full bg-accent transition-transform"
                    style={{
                      transform: `scaleX(${batchProgress.current / Math.max(1, batchProgress.total)})`,
                      transformOrigin: "left",
                    }}
                  />
                </div>
              </div>
            )}

            <footer className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                disabled={batchProgress !== null}
                onClick={() => setBatchModalOpen(false)}
                className={SECONDARY_BUTTON}
              >
                Anuluj
              </button>
              <button
                type="button"
                data-testid="batch-install-confirm-btn"
                disabled={batchProgress !== null || (batchSummary.pythonDeps.length > 0 && !batchAcceptDeps)}
                onClick={() => void runBatchInstall()}
                className={PRIMARY_BUTTON}
              >
                {batchProgress
                  ? `Instaluję (${batchProgress.current}/${batchProgress.total})…`
                  : `Zatwierdź (${batchSummary.requiredConsent}) i zainstaluj (${selectedItems.length})`}
              </button>
            </footer>
          </div>
        </div>
      )}
    </section>
  );
}
