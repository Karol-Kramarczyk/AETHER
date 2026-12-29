import { useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { fold } from "../services/text";
import type { PluginListResponse, PluginRecord, PluginStatus, TaskRecord } from "../types/system";
import {
  Notice,
  permissionBadges,
  PLUGIN_FILTERS,
  PluginIcon,
  riskSummary,
  type PluginFilter,
} from "./plugins/pluginInfo";
import { PluginPanel } from "./plugins/PluginPanel";
import { Badge, DataList, FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON, type Health } from "./settings/ui";

interface PluginSettingsCardProps {
  pluginsData: PluginListResponse | null;
  busy: boolean;
  transport?: AetherTransport;
  onTaskStarted?: (task: TaskRecord) => void;
  onRefresh: () => Promise<void> | void;
  onValidate: (pluginId: string) => Promise<void> | void;
  onTest: (pluginId: string) => Promise<void> | void;
  onAccept: (pluginId: string) => Promise<void> | void;
  onEnable: (pluginId: string) => Promise<void> | void;
  onDisable: (pluginId: string) => Promise<void> | void;
  onRevoke: (pluginId: string) => Promise<void> | void;
  /** Validation followed by isolated tests; changes nothing the user has to agree to. */
  onPrepare?: (pluginId: string) => Promise<void> | void;
  /** Acceptance and enabling, after the user has seen the risk summary. */
  onAcceptAndEnable?: (pluginId: string) => Promise<void> | void;
}

const PLUGIN_STATUS_LABEL: Record<PluginStatus, string> = {
  disabled: "Wyłączony",
  validated: "Zwalidowany",
  tested: "Przetestowany",
  accepted: "Zaakceptowany",
  enabled: "Aktywny",
  rejected: "Odrzucony",
  tampered: "Zmodyfikowany / wymaga ponownej akceptacji",
};

const PLUGIN_STATUS_HEALTH: Record<PluginStatus, Health> = {
  disabled: "off",
  validated: "off",
  tested: "off",
  accepted: "off",
  enabled: "ok",
  rejected: "warn",
  tampered: "warn",
};

function canRunIsolatedTests(plugin: PluginRecord): boolean {
  if (plugin.status === "rejected" || plugin.status === "tampered") {
    return false;
  }
  return Boolean(plugin.validation?.passed && plugin.validation.sha256 === plugin.sha256);
}

function canAcceptPlugin(plugin: PluginRecord): boolean {
  if (!canRunIsolatedTests(plugin) || plugin.accepted) {
    return false;
  }
  return Boolean(plugin.test_report?.passed && plugin.test_report.sha256 === plugin.sha256);
}

function canEnablePlugin(plugin: PluginRecord): boolean {
  return (
    plugin.accepted &&
    !plugin.enabled &&
    plugin.status !== "tampered" &&
    plugin.status !== "rejected"
  );
}

interface PluginCardProps extends Omit<PluginSettingsCardProps, "pluginsData" | "onRefresh"> {
  plugin: PluginRecord;
}

function PluginCard({
  plugin,
  busy,
  transport,
  onTaskStarted,
  onValidate,
  onTest,
  onAccept,
  onEnable,
  onDisable,
  onRevoke,
  onPrepare,
  onAcceptAndEnable,
}: PluginCardProps) {
  const [guideOpen, setGuideOpen] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);
  const { read, write } = plugin.permissions.filesystem;
  const canEnable = canEnablePlugin(plugin);
  const readyToAccept = canAcceptPlugin(plugin);
  const blocked = plugin.status === "rejected" || plugin.status === "tampered";
  const examples = plugin.tools.flatMap((tool) => tool.examples ?? []);
  const canOpen = plugin.enabled && Boolean(transport?.runPluginTool) && onTaskStarted !== undefined;

  const step = (
    kind: string,
    label: string,
    action: (pluginId: string) => Promise<void> | void,
    disabled = false
  ) => (
    <button
      type="button"
      data-testid={`plugin-${kind}-btn-${plugin.id}`}
      disabled={busy || disabled}
      onClick={() => void action(plugin.id)}
      className={SECONDARY_BUTTON}
    >
      {label}
    </button>
  );

  return (
    <article
      data-testid={`plugin-item-${plugin.id}`}
      className={`flex flex-col gap-3 rounded-xl border bg-[#111217] p-4 ${
        plugin.enabled ? "border-accent/45" : "border-white/8"
      } ${panelOpen || guideOpen ? "sm:col-span-2" : ""}`}
    >
      <div className="flex items-start gap-3">
        <span className="mt-0.5 text-accent-text">
          <PluginIcon name={plugin.icon} />
        </span>
        <h3 className="min-w-0 flex-1 text-sm font-semibold">{plugin.name}</h3>
        <Badge testId={`plugin-status-${plugin.id}`} health={PLUGIN_STATUS_HEALTH[plugin.status]}>
          {PLUGIN_STATUS_LABEL[plugin.status]}
        </Badge>
      </div>
      <p className="leading-relaxed text-[#F2F2F5]/65">{plugin.description}</p>
      <ul aria-label="Uprawnienia" className="flex flex-wrap gap-1.5">
        {permissionBadges(plugin).map((badge) => (
          <li
            key={badge.label}
            title={badge.title}
            className={`rounded-md px-2 py-0.5 text-[11px] ${
              badge.consent ? "bg-[#E5A93C]/12 text-[#F2C97D]" : "bg-white/6 text-[#F2F2F5]/75"
            }`}
          >
            {badge.label}
          </li>
        ))}
      </ul>

      {plugin.status === "tampered" && (
        <p
          data-testid={`plugin-tampered-warning-${plugin.id}`}
          className="rounded-lg bg-[#E05A6D]/12 px-3 py-2 text-[#F4A6B0]"
        >
          Wykryto zmianę plików rozszerzenia po akceptacji (niezgodny skrót SHA-256). Wtyczka została
          wyłączona i wymaga ponownej walidacji, testów izolowanych oraz akceptacji.
        </p>
      )}
      {plugin.last_error && !blocked && <Notice>{plugin.last_error}</Notice>}

      <div className="mt-auto flex flex-wrap items-center gap-2">
        {canOpen && (
          <button
            type="button"
            data-testid={`plugin-open-btn-${plugin.id}`}
            aria-expanded={panelOpen}
            onClick={() => setPanelOpen(!panelOpen)}
            className={PRIMARY_BUTTON}
          >
            {panelOpen ? "Zamknij panel" : "Otwórz"}
          </button>
        )}
        {!plugin.enabled && !canEnable && onPrepare && onAcceptAndEnable && !guideOpen && (
          <button
            type="button"
            data-testid={`plugin-activate-btn-${plugin.id}`}
            disabled={busy}
            onClick={() => {
              setGuideOpen(true);
              if (!readyToAccept) {
                void onPrepare(plugin.id);
              }
            }}
            className={PRIMARY_BUTTON}
          >
            Sprawdź i włącz…
          </button>
        )}
        {plugin.enabled
          ? step("disable", "Wyłącz", onDisable)
          : (canEnable || !onPrepare) && step("enable", "Włącz", onEnable, !canEnable)}
      </div>

      {guideOpen && !plugin.enabled && onAcceptAndEnable && (
        <div
          data-testid={`plugin-guide-${plugin.id}`}
          className="space-y-3 rounded-lg border border-white/10 bg-white/4 p-3"
        >
          {readyToAccept ? (
            <>
              <p className="font-medium">Walidacja i testy w izolacji zaliczone. Po włączeniu ta wtyczka:</p>
              <ul className="list-disc space-y-1 pl-4 text-[#F2F2F5]/80">
                {riskSummary(plugin).map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
              <p className="text-[#F2F2F5]/55">
                Zgoda dotyczy tylko tej wersji plików. Każda zmiana wyłącza wtyczkę.
              </p>
            </>
          ) : (
            <p className={busy ? "" : "text-[#F4A6B0]"}>
              {busy
                ? "Sprawdzam kod i uruchamiam testy w izolacji…"
                : "Wtyczka nie przeszła sprawdzenia, więc nie można jej włączyć. Powód jest w szczegółach."}
            </p>
          )}
          <div className="flex gap-2">
            {readyToAccept && (
              <button
                type="button"
                data-testid={`plugin-accept-enable-btn-${plugin.id}`}
                disabled={busy}
                onClick={() => {
                  setGuideOpen(false);
                  void onAcceptAndEnable(plugin.id);
                }}
                className={PRIMARY_BUTTON}
              >
                Akceptuję i włączam
              </button>
            )}
            <button type="button" onClick={() => setGuideOpen(false)} className={SECONDARY_BUTTON}>
              {readyToAccept ? "Nie teraz" : "Zamknij"}
            </button>
          </div>
        </div>
      )}

      {panelOpen && canOpen && transport && (
        <div className="border-t border-white/8 pt-4">
          <PluginPanel plugin={plugin} transport={transport} onTask={onTaskStarted} />
        </div>
      )}

      <details className="border-t border-white/8 pt-3" open={blocked || undefined}>
        <summary className="cursor-pointer text-[#F2F2F5]/60 hover:text-white">Szczegóły i cykl życia</summary>
        <div className="mt-3 space-y-3">
          <DataList
            items={[
              ["Identyfikator", <code key="id">{plugin.id}</code>],
              ["Wersja i autor", `${plugin.version} · ${plugin.author}`],
              ["Skrót SHA-256", <code key="sha">{plugin.sha256.slice(0, 12)}</code>],
              ["Poziom ryzyka", plugin.risk_level],
              ["Sieć", plugin.permissions.network ? "tak" : "nie"],
              ["Odczyt plików", read.join(", ") || "brak"],
              ["Zapis plików", write.join(", ") || "brak"],
              ["Uprawnienia administratora", plugin.permissions.admin ? "tak" : "nie"],
            ]}
          />
          <div>
            <p className="font-medium">Akcje</p>
            <ul className="mt-1 space-y-1 text-[#F2F2F5]/70">
              {plugin.tools.map((tool) => (
                <li key={tool.name}>
                  <code className="text-accent-text">{tool.name}</code>
                  {tool.risk_level && ` (${tool.risk_level})`}: {tool.short_description ?? tool.description}
                </li>
              ))}
            </ul>
          </div>
          {examples.length > 0 && (
            <p className="leading-relaxed text-[#F2F2F5]/70">
              <span className="font-medium text-[#F2F2F5]">Przykłady poleceń: </span>
              {examples.map((example) => `„${example}”`).join(", ")}
            </p>
          )}
          {plugin.validation && (
            <div
              data-testid={`plugin-validation-report-${plugin.id}`}
              className={`rounded-lg px-3 py-2 ${
                plugin.validation.passed ? "bg-[#5AC89A]/10 text-[#BFEFD9]" : "bg-[#E05A6D]/10 text-[#F4A6B0]"
              }`}
            >
              <p className="font-medium">
                Walidacja statyczna: {plugin.validation.passed ? "Zakończona pomyślnie" : "Odrzucona"}
              </p>
              {plugin.validation.issues.length > 0 && (
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  {plugin.validation.issues.map((issue, idx) => (
                    <li key={idx}>
                      <code>{issue.code}</code>: {issue.message}
                      {issue.location ? ` (${issue.location})` : ""}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {plugin.test_report && (
            <div
              data-testid={`plugin-test-report-${plugin.id}`}
              className={`rounded-lg px-3 py-2 ${
                plugin.test_report.passed ? "bg-white/6 text-[#F2F2F5]/85" : "bg-[#E05A6D]/10 text-[#F4A6B0]"
              }`}
            >
              <p className="font-medium tabular-nums">
                Testy izolowane: {plugin.test_report.passed ? "Zaliczone" : "Nieudane"} (
                {Math.round(plugin.test_report.duration_ms)} ms)
              </p>
              <ul className="mt-1 space-y-0.5">
                {plugin.test_report.checks.map((chk, idx) => (
                  <li key={idx}>
                    {chk.passed ? "✓" : "✕"} {chk.name}: {chk.details}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {step("validate", "Waliduj", onValidate)}
            {step("test", "Testuj izolowanie", onTest, !canRunIsolatedTests(plugin))}
            {step("accept", "Akceptuj", onAccept, !readyToAccept)}
            {onPrepare && !plugin.enabled && !canEnable && step("enable", "Włącz", onEnable, true)}
            {(plugin.accepted || plugin.enabled) && step("revoke", "Cofnij akceptację", onRevoke)}
          </div>
        </div>
      </details>
    </article>
  );
}

/** Plugin Hub: every installed plugin with search, filters and its safe way to activation. */
export function PluginSettingsCard({ pluginsData, busy, onRefresh, ...actions }: PluginSettingsCardProps) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<PluginFilter>("all");
  const plugins = pluginsData?.plugins ?? [];
  const words = fold(query);
  const shown = plugins.filter(
    (plugin) =>
      (filter === "all" || (filter === "enabled" ? plugin.enabled : plugin.category === filter)) &&
      fold(
        [plugin.name, plugin.id, plugin.description, ...plugin.tools.flatMap((t) => [t.title, ...(t.examples ?? [])])].join(" ")
      ).includes(words)
  );
  const enabledCount = plugins.filter((plugin) => plugin.enabled).length;

  return (
    <section data-testid="plugins-settings-card" className="space-y-4 text-xs text-[#F2F2F5]">
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="search"
          aria-label="Szukaj wtyczek"
          placeholder="Szukaj wtyczek…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className={`${FIELD} min-w-40 flex-1`}
        />
        <span className="text-[#F2F2F5]/55 tabular-nums">
          Aktywne: {enabledCount} z {plugins.length}
        </span>
        <button
          type="button"
          data-testid="plugins-refresh-btn"
          disabled={busy}
          onClick={() => void onRefresh()}
          className={SECONDARY_BUTTON}
        >
          {busy ? "Pracuję…" : "Wczytaj ponownie"}
        </button>
      </div>
      <div role="group" aria-label="Filtr wtyczek" className="flex flex-wrap gap-1">
        {PLUGIN_FILTERS.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={filter === item.id}
            onClick={() => setFilter(item.id)}
            className={`rounded-lg px-2.5 py-1.5 ${
              filter === item.id ? "bg-white/10 text-white" : "text-[#F2F2F5]/60 hover:bg-white/5"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
      {shown.length === 0 && (
        <p className="py-3 text-[#F2F2F5]/60">
          {plugins.length === 0 ? "Nie wykryto żadnych wtyczek." : "Żadna wtyczka nie pasuje do filtra."}
        </p>
      )}
      <div className="grid items-start gap-3 sm:grid-cols-2">
        {shown.map((plugin) => (
          <PluginCard key={plugin.id} plugin={plugin} busy={busy} {...actions} />
        ))}
      </div>
      {pluginsData?.isolation_notice && (
        <p data-testid="plugins-isolation-notice" className="leading-relaxed text-[#F2F2F5]/50">
          {pluginsData.isolation_notice}
        </p>
      )}
    </section>
  );
}
