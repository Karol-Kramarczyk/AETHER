import type { PluginListResponse, PluginRecord, PluginStatus } from "../types/system";

interface PluginSettingsCardProps {
  pluginsData: PluginListResponse | null;
  busy: boolean;
  onRefresh: () => Promise<void> | void;
  onValidate: (pluginId: string) => Promise<void> | void;
  onTest: (pluginId: string) => Promise<void> | void;
  onAccept: (pluginId: string) => Promise<void> | void;
  onEnable: (pluginId: string) => Promise<void> | void;
  onDisable: (pluginId: string) => Promise<void> | void;
  onRevoke: (pluginId: string) => Promise<void> | void;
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

const PLUGIN_STATUS_STYLE: Record<PluginStatus, string> = {
  disabled: "bg-white/10 text-[#F2F2F5]/75",
  validated: "bg-[#9275E8]/20 text-[#C5B4FA]",
  tested: "bg-[#7AA7E8]/20 text-[#A7C7F5]",
  accepted: "bg-[#5AC89A]/20 text-[#7FDAB3]",
  enabled: "bg-[#5AC89A]/25 text-[#BFEFD9] ring-1 ring-[#5AC89A]/40",
  rejected: "bg-[#E05A6D]/20 text-[#F4A6B0]",
  tampered: "bg-[#E05A6D]/25 text-[#F4A6B0] ring-1 ring-[#E05A6D]/45",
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

export function PluginSettingsCard({
  pluginsData,
  busy,
  onRefresh,
  onValidate,
  onTest,
  onAccept,
  onEnable,
  onDisable,
  onRevoke,
}: PluginSettingsCardProps) {
  const plugins = pluginsData?.plugins ?? [];

  return (
    <div
      data-testid="plugins-settings-card"
      className="aether-tactical-panel aether-chamfer space-y-4 border border-white/15 bg-[#13151B] p-4 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] tabular-nums text-[#9275E8]">
            Rozszerzenia i pluginy ({plugins.length})
          </h2>
          <p className="mt-1 text-[#F2F2F5]/75">
            Pluginy są <strong>domyślnie wyłączone</strong> i nie mogą aktywować się samodzielnie.
            Uruchomienie wymaga walidacji statycznej, testów izolowanych oraz jawnej akceptacji
            użytkownika.
          </p>
        </div>

        <button
          type="button"
          data-testid="plugins-refresh-btn"
          disabled={busy}
          onClick={() => void onRefresh()}
          className="aether-cut-sm shrink-0 border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#D4C7FC] transition hover:bg-[#7B3FE4]/35 disabled:opacity-50"
        >
          {busy ? "Odświeżanie..." : "Odśwież pluginy"}
        </button>
      </div>

      {pluginsData?.isolation_notice && (
        <p
          data-testid="plugins-isolation-notice"
          className="rounded-[3px] border border-[#7B3FE4]/35 border-l-2 border-l-[#9275E8] bg-[#0A0B0E] px-3 py-2 text-[11px] text-[#F2F2F5]/75"
        >
          {pluginsData.isolation_notice}
        </p>
      )}

      {plugins.length === 0 ? (
        <p className="rounded-[3px] border border-white/10 bg-[#0A0B0E] px-3 py-3 text-[#F2F2F5]/55">
          Nie wykryto jeszcze żadnych rozszerzeń w katalogu pluginów.
        </p>
      ) : (
        <div className="space-y-3">
          {plugins.map((plugin) => {
            const canTest = canRunIsolatedTests(plugin);
            const canAccept = canAcceptPlugin(plugin);
            const canEnable = canEnablePlugin(plugin);
            const readList =
              plugin.permissions.filesystem.read.length > 0
                ? plugin.permissions.filesystem.read.join(", ")
                : "brak";
            const writeList =
              plugin.permissions.filesystem.write.length > 0
                ? plugin.permissions.filesystem.write.join(", ")
                : "brak";

            return (
              <article
                key={plugin.id}
                data-testid={`plugin-item-${plugin.id}`}
                className="space-y-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3.5"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-[#F2F2F5]">{plugin.name}</h3>
                      <code className="rounded-[2px] border border-white/10 bg-[#13151B] px-1.5 py-0.5 font-mono text-[10px] text-[#C5B4FA]">
                        {plugin.id}
                      </code>
                      <span className="font-mono text-[10px] uppercase tracking-[0.08em] tabular-nums text-[#F2F2F5]/50">
                        v{plugin.version} · schemat {plugin.schema_version}
                      </span>
                    </div>
                    <p className="mt-1 text-[#F2F2F5]/75">{plugin.description}</p>
                    <p className="mt-1 font-mono text-[10px] text-[#F2F2F5]/50">
                      Autor: <span className="text-[#F2F2F5]/75">{plugin.author}</span> · SHA-256:{" "}
                      <code className="text-[#F2F2F5]/70">{plugin.sha256.slice(0, 12)}</code>
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-[2px] border border-[#7B3FE4]/50 bg-[#7B3FE4]/20 px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-[#C5B4FA]">
                      {plugin.risk_level}
                    </span>
                    <span
                      data-testid={`plugin-status-${plugin.id}`}
                      className={`rounded-[2px] px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] ${PLUGIN_STATUS_STYLE[plugin.status]}`}
                    >
                      {PLUGIN_STATUS_LABEL[plugin.status]}
                    </span>
                  </div>
                </div>

                {plugin.status === "tampered" && (
                  <p
                    data-testid={`plugin-tampered-warning-${plugin.id}`}
                    className="rounded-[3px] border border-[#E05A6D]/50 border-l-2 border-l-[#E05A6D] bg-[#E05A6D]/15 px-3 py-2 text-[11px] text-[#F4A6B0]"
                  >
                    Wykryto zmianę plików rozszerzenia po akceptacji (niezgodny skrót SHA-256).
                    Plugin został automatycznie wyłączony i wymaga ponownej walidacji, testów
                    izolowanych oraz akceptacji.
                  </p>
                )}

                <div className="grid gap-2 rounded-[3px] border border-white/10 bg-[#13151B] p-2.5 text-[11px] sm:grid-cols-2">
                  <div>
                    <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#F2F2F5]/85">
                      Uprawnienia:
                    </span>
                    <ul className="mt-1 space-y-0.5 text-[#F2F2F5]/65">
                      <li>Odczyt FS: {readList}</li>
                      <li>Zapis FS: {writeList}</li>
                      <li>
                        Sieć:{" "}
                        <strong className="text-[#F2F2F5]">
                          {plugin.permissions.network ? "Tak" : "Nie"}
                        </strong>{" "}
                        · Admin:{" "}
                        <strong
                          className={
                            plugin.permissions.admin ? "text-[#F4A6B0]" : "text-[#F2F2F5]"
                          }
                        >
                          {plugin.permissions.admin ? "Tak" : "Nie"}
                        </strong>
                      </li>
                    </ul>
                  </div>

                  <div>
                    <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#F2F2F5]/85">
                      Możliwości i narzędzia ({plugin.tools.length}):
                    </span>
                    {plugin.capabilities.length > 0 && (
                      <p className="mt-1 text-[#F2F2F5]/60">
                        Capabilities: {plugin.capabilities.join(", ")}
                      </p>
                    )}
                    <ul className="mt-1 space-y-0.5 text-[#F2F2F5]/70">
                      {plugin.tools.map((tool) => (
                        <li key={tool.name}>
                          <code className="text-[#C5B4FA]">{tool.name}</code> —{" "}
                          {tool.short_description ?? tool.description}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>

                {plugin.validation && (
                  <div
                    data-testid={`plugin-validation-report-${plugin.id}`}
                    className={`rounded-[3px] border px-3 py-2 text-[11px] ${
                      plugin.validation.passed
                        ? "border-[#5AC89A]/35 bg-[#5AC89A]/10 text-[#BFEFD9]"
                        : "border-[#E05A6D]/40 bg-[#E05A6D]/10 text-[#F4A6B0]"
                    }`}
                  >
                    <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.12em]">
                      Walidacja statyczna:{" "}
                      {plugin.validation.passed ? "Zakończona pomyślnie" : "Odrzucona"}
                    </p>
                    {plugin.validation.issues.length > 0 && (
                      <ul className="mt-1 list-disc space-y-0.5 pl-4">
                        {plugin.validation.issues.map((issue, idx) => (
                          <li key={idx}>
                            <code className="font-semibold">{issue.code}</code>: {issue.message}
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
                    className={`rounded-[3px] border px-3 py-2 text-[11px] ${
                      plugin.test_report.passed
                        ? "border-[#7AA7E8]/40 bg-[#7AA7E8]/10 text-[#D0E2FA]"
                        : "border-[#E05A6D]/40 bg-[#E05A6D]/10 text-[#F4A6B0]"
                    }`}
                  >
                    <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.12em] tabular-nums">
                      Testy izolowane:{" "}
                      {plugin.test_report.passed ? "Zaliczone" : "Nieudane"} (
                      {Math.round(plugin.test_report.duration_ms)} ms)
                    </p>
                    <ul className="mt-1 space-y-0.5">
                      {plugin.test_report.checks.map((chk, idx) => (
                        <li key={idx}>
                          <span>{chk.passed ? "✓" : "✕"} </span>
                          <strong>{chk.name}</strong>: {chk.details}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-2 border-t border-white/10 pt-2.5">
                  <button
                    type="button"
                    data-testid={`plugin-validate-btn-${plugin.id}`}
                    disabled={busy}
                    onClick={() => void onValidate(plugin.id)}
                    className="aether-cut-sm border border-white/15 bg-[#13151B] px-2.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#F2F2F5]/85 transition hover:border-[#9275E8]/70 disabled:opacity-45"
                  >
                    Waliduj
                  </button>

                  <button
                    type="button"
                    data-testid={`plugin-test-btn-${plugin.id}`}
                    disabled={busy || !canTest}
                    onClick={() => void onTest(plugin.id)}
                    className="aether-cut-sm border border-white/15 bg-[#13151B] px-2.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#F2F2F5]/85 transition hover:border-[#9275E8]/70 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    Testuj izolowanie
                  </button>

                  <button
                    type="button"
                    data-testid={`plugin-accept-btn-${plugin.id}`}
                    disabled={busy || !canAccept}
                    onClick={() => void onAccept(plugin.id)}
                    className="aether-cut-sm border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-2.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#D4C7FC] transition hover:bg-[#7B3FE4]/35 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    Akceptuj
                  </button>

                  {plugin.enabled ? (
                    <button
                      type="button"
                      data-testid={`plugin-disable-btn-${plugin.id}`}
                      disabled={busy}
                      onClick={() => void onDisable(plugin.id)}
                      className="aether-cut-sm border border-[#E5A93C]/50 bg-[#E5A93C]/15 px-2.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#F2C97D] transition hover:bg-[#E5A93C]/25 disabled:opacity-45"
                    >
                      Wyłącz
                    </button>
                  ) : (
                    <button
                      type="button"
                      data-testid={`plugin-enable-btn-${plugin.id}`}
                      disabled={busy || !canEnable}
                      onClick={() => void onEnable(plugin.id)}
                      className="aether-cut-sm bg-[#7B3FE4] px-3 py-1.5 font-mono text-[10px] font-bold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:bg-[#9275E8] disabled:cursor-not-allowed disabled:bg-white/10 disabled:text-[#F2F2F5]/40"
                    >
                      Włącz
                    </button>
                  )}

                  {(plugin.accepted || plugin.enabled) && (
                    <button
                      type="button"
                      data-testid={`plugin-revoke-btn-${plugin.id}`}
                      disabled={busy}
                      onClick={() => void onRevoke(plugin.id)}
                      className="aether-cut-sm border border-[#E05A6D]/50 bg-[#E05A6D]/12 px-2.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/25 disabled:opacity-45"
                    >
                      Cofnij akceptację
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
