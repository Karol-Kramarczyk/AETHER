import { useState, type FormEvent } from "react";
import type {
  PluginCandidate,
  PluginCandidateListResponse,
  PluginCandidateStatus,
  PluginFactoryGeneratePayload,
} from "../types/system";
import { formatTimestamp } from "./TaskTile";

export interface PluginFactoryCardProps {
  variant?: "settings" | "hud";
  candidatesData: PluginCandidateListResponse | null;
  loading?: boolean;
  generating?: boolean;
  actionCandidateId?: string | null;
  geminiConfigured?: boolean;
  errorMessage?: string | null;
  feedbackMessage?: string | null;
  onRefresh?: () => Promise<void> | void;
  onGenerate?: (payload: PluginFactoryGeneratePayload) => Promise<boolean | void> | void;
  onInstall: (candidateId: string) => Promise<void> | void;
  onReject: (candidateId: string) => Promise<void> | void;
  onOpenSettings?: () => void;
}

const CANDIDATE_STATUS_LABEL: Record<PluginCandidateStatus, string> = {
  ready_for_approval: "Gotowy do akceptacji",
  installed: "Zainstalowany (wyłączony)",
  rejected: "Odrzucony",
  failed: "Nieudany",
};

const CANDIDATE_STATUS_STYLE: Record<PluginCandidateStatus, string> = {
  ready_for_approval: "bg-accent-soft/25 text-accent-pale ring-1 ring-accent-soft/45",
  installed: "bg-ok/20 text-ok-text ring-1 ring-ok/35",
  rejected: "bg-tint/10 text-muted",
  failed: "bg-danger/20 text-danger-text ring-1 ring-danger/40",
};

function getRiskBadgeStyle(riskLevel: string): string {
  switch (riskLevel) {
    case "R3":
    case "R4":
      return "border border-danger/45 bg-danger/15 text-danger-text";
    case "R2":
      return "border border-warn/40 bg-warn/15 text-warn-text";
    case "R1":
      return "border border-info/40 bg-info/15 text-info-text";
    case "R0":
    default:
      return "border border-accent-soft/40 bg-accent-soft/20 text-accent-text";
  }
}

type CodeTab = "code" | "tests" | "manifest";

interface CandidateItemProps {
  candidate: PluginCandidate;
  busy: boolean;
  isCurrentAction: boolean;
  onInstall: (candidateId: string) => Promise<void> | void;
  onReject: (candidateId: string) => Promise<void> | void;
}

function CandidateItem({
  candidate,
  busy,
  isCurrentAction,
  onInstall,
  onReject,
}: CandidateItemProps) {
  const [codeExpanded, setCodeExpanded] = useState(false);
  const [attemptsExpanded, setAttemptsExpanded] = useState(false);
  const [activeTab, setActiveTab] = useState<CodeTab>("code");

  const isPendingApproval = candidate.status === "ready_for_approval";
  const canInstall = isPendingApproval && candidate.ast_passed && candidate.tests_passed;
  const codePanelId = `plugin-candidate-code-${candidate.candidate_id}`;
  const hasTestCode = candidate.test_code_preview.trim().length > 0;
  const hasManifest = candidate.manifest && Object.keys(candidate.manifest).length > 0;

  const activePreviewContent =
    activeTab === "tests"
      ? candidate.test_code_preview || "(Brak kodu testów do podglądu)"
      : activeTab === "manifest"
        ? JSON.stringify(candidate.manifest ?? {}, null, 2)
        : candidate.code_preview || "(Brak kodu pluginu do podglądu)";

  return (
    <article
      data-testid={`plugin-candidate-item-${candidate.candidate_id}`}
      data-candidate-status={candidate.status}
      className="space-y-3 rounded-lg border border-edge bg-canvas p-3.5 text-xs"
    >
      {/* Header: title, plugin_id, version, manifest version, risk & status */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <h3
              data-testid={`plugin-candidate-name-${candidate.candidate_id}`}
              className="text-sm font-semibold text-fg"
            >
              {candidate.name}
            </h3>
            <code className="rounded-lg border border-edge bg-surface px-1.5 py-0.5 font-mono text-[10px] text-accent-text">
              {candidate.plugin_id}
            </code>
            <span
              data-testid={`plugin-candidate-manifest-${candidate.candidate_id}`}
              className="text-[11px] tabular-nums text-muted"
            >
              v{candidate.version} · Manifest {candidate.manifest_version}
            </span>
          </div>
          <p className="text-fg/75">{candidate.description}</p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <span
            data-testid={`plugin-candidate-risk-${candidate.candidate_id}`}
            className={`rounded-lg px-2 py-0.5 text-[11px] font-semibold ${getRiskBadgeStyle(candidate.risk_level)}`}
          >
            {candidate.risk_level}
          </span>
          <span
            data-testid={`plugin-candidate-status-${candidate.candidate_id}`}
            className={`rounded-lg px-2.5 py-0.5 text-[11px] font-semibold ${CANDIDATE_STATUS_STYLE[candidate.status]}`}
          >
            {CANDIDATE_STATUS_LABEL[candidate.status]}
          </span>
        </div>
      </div>

      {/* Verification badges: AST, Pytest, Attempts, Heavy Brain */}
      <div className="flex flex-wrap items-center gap-1.5 text-[11px] ">
        <span
          data-testid={`plugin-candidate-ast-${candidate.candidate_id}`}
          className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 font-semibold ${
            candidate.ast_passed
              ? "border-ok/45 bg-ok/15 text-ok-text"
              : "border-danger/50 bg-danger/15 text-danger-text"
          }`}
        >
          <span aria-hidden="true">{candidate.ast_passed ? "✓" : "✕"}</span>
          {candidate.ast_passed ? "AST OK" : "AST Błąd"}
        </span>

        <span
          data-testid={`plugin-candidate-pytest-${candidate.candidate_id}`}
          className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 font-semibold ${
            candidate.tests_passed
              ? "border-info/50 bg-info/15 text-info-text"
              : "border-danger/50 bg-danger/15 text-danger-text"
          }`}
        >
          <span aria-hidden="true">{candidate.tests_passed ? "✓" : "✕"}</span>
          {candidate.tests_passed ? "Pytest OK" : "Pytest Błąd"}
        </span>

        <span
          data-testid={`plugin-candidate-attempts-${candidate.candidate_id}`}
          className="rounded-lg border border-edge bg-surface px-2 py-0.5 tabular-nums text-fg/85"
        >
          Próby: {candidate.attempts_used}/{candidate.max_attempts}
        </span>
      </div>

      {/* Zero self-activation notice */}
      {!candidate.enabled && (
        <p
          data-testid={`plugin-candidate-disabled-notice-${candidate.candidate_id}`}
          className="rounded-lg border border-accent/35 bg-surface px-2.5 py-1.5 text-[11px] text-fg/75"
        >
          <strong className="text-[11px] text-accent-text">
            Domyślnie wyłączony (brak auto-aktywacji):
          </strong>{" "}
          {candidate.status === "installed"
            ? "Plugin zapisano jako wyłączony. Możesz go ręcznie zweryfikować i włączyć w sekcji Rozszerzenia i pluginy."
            : "Pakiet ma status enabled: false — instalacja zapisuje kod lokalnie bez automatycznego uruchamiania."}
        </p>
      )}

      {/* Candidate error report (if failed) */}
      {candidate.error && (
        <p
          data-testid={`plugin-candidate-error-${candidate.candidate_id}`}
          role="alert"
          className="rounded-lg border border-danger/45 bg-danger/10 px-3 py-2 text-[11px] text-danger-text"
        >
          {candidate.error}
        </p>
      )}

      {/* Expandable code / tests / manifest preview */}
      <div className="overflow-hidden rounded-lg border border-edge bg-surface">
        <button
          type="button"
          data-testid={`plugin-candidate-code-toggle-${candidate.candidate_id}`}
          aria-expanded={codeExpanded}
          aria-controls={codePanelId}
          onClick={() => setCodeExpanded((prev) => !prev)}
          className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-[11px] font-semibold text-fg/85 transition hover:bg-accent/15"
        >
          <span className="flex items-center gap-1.5">
            <span aria-hidden="true" className="font-mono text-accent-soft">
              {codeExpanded ? "▾" : "▸"}
            </span>
            <span>Podgląd kodu i manifestu</span>
          </span>
          <span className="text-accent-text">{codeExpanded ? "Zwiń kod" : "Rozwiń kod"}</span>
        </button>

        {codeExpanded && (
          <div id={codePanelId} className="space-y-2 border-t border-edge bg-canvas p-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                data-testid={`plugin-candidate-tab-code-${candidate.candidate_id}`}
                onClick={() => setActiveTab("code")}
                className={`rounded-lg border px-2 py-0.5 font-mono text-[10px] transition ${
                  activeTab === "code"
                    ? "border-accent-soft/60 bg-accent/25 text-accent-pale"
                    : "border-edge bg-surface text-muted hover:text-fg"
                }`}
              >
                plugin.py
              </button>
              {hasTestCode && (
                <button
                  type="button"
                  data-testid={`plugin-candidate-tab-tests-${candidate.candidate_id}`}
                  onClick={() => setActiveTab("tests")}
                  className={`rounded-lg border px-2 py-0.5 font-mono text-[10px] transition ${
                    activeTab === "tests"
                      ? "border-accent-soft/60 bg-accent/25 text-accent-pale"
                      : "border-edge bg-surface text-muted hover:text-fg"
                  }`}
                >
                  test_plugin.py
                </button>
              )}
              {hasManifest && (
                <button
                  type="button"
                  data-testid={`plugin-candidate-tab-manifest-${candidate.candidate_id}`}
                  onClick={() => setActiveTab("manifest")}
                  className={`rounded-lg border px-2 py-0.5 font-mono text-[10px] transition ${
                    activeTab === "manifest"
                      ? "border-accent-soft/60 bg-accent/25 text-accent-pale"
                      : "border-edge bg-surface text-muted hover:text-fg"
                  }`}
                >
                  manifest.json
                </button>
              )}
            </div>

            <pre
              data-testid={`plugin-candidate-code-preview-${candidate.candidate_id}`}
              className="max-h-56 overflow-auto whitespace-pre rounded-lg border border-edge bg-surface p-2.5 font-mono text-[11px] leading-relaxed text-fg/90"
            >
              <code>{activePreviewContent}</code>
            </pre>
          </div>
        )}
      </div>

      {/* Optional collapsible repair attempts trace */}
      {candidate.attempts.length > 0 && (
        <div className="space-y-1.5">
          <button
            type="button"
            data-testid={`plugin-candidate-attempts-toggle-${candidate.candidate_id}`}
            aria-expanded={attemptsExpanded}
            onClick={() => setAttemptsExpanded((prev) => !prev)}
            className="text-[11px] text-muted transition hover:text-accent-text"
          >
            {attemptsExpanded ? "▾ Ukryj" : "▸ Pokaż"} przebieg pętli naprawczej (
            {candidate.attempts.length})
          </button>

          {attemptsExpanded && (
            <ul
              data-testid={`plugin-candidate-attempts-list-${candidate.candidate_id}`}
              className="space-y-1.5 rounded-lg border border-edge bg-surface p-2.5 text-[11px]"
            >
              {candidate.attempts.map((attempt) => (
                <li
                  key={`${candidate.candidate_id}-attempt-${attempt.attempt}`}
                  className="space-y-1 rounded-lg border border-edge bg-canvas p-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-medium text-fg">
                      Próba #{attempt.attempt} · AST: {attempt.ast_valid ? "OK" : "Błąd"} · Pytest:{" "}
                      {attempt.tests_passed ? "OK" : "Błąd"}
                    </span>
                    <span className="font-mono text-[10px] tabular-nums text-muted">
                      {Math.round(attempt.duration_ms)} ms
                      {attempt.returncode !== null ? ` · kod ${attempt.returncode}` : ""}
                    </span>
                  </div>
                  {attempt.ast_issues.length > 0 && (
                    <p className="text-danger-text">AST: {attempt.ast_issues.join("; ")}</p>
                  )}
                  {attempt.traceback_excerpt.trim().length > 0 && (
                    <pre className="max-h-24 overflow-auto whitespace-pre-wrap rounded-lg bg-surface p-1.5 font-mono text-[10px] text-warn-text">
                      {attempt.traceback_excerpt}
                    </pre>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Actions & timestamp */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-edge pt-2.5">
        <span className="text-[11px] tabular-nums text-muted">
          Utworzono: {formatTimestamp(candidate.created_at)}
        </span>

        {isPendingApproval && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid={`plugin-candidate-install-btn-${candidate.candidate_id}`}
              disabled={busy || !canInstall}
              onClick={() => void onInstall(candidate.candidate_id)}
              className="rounded-lg bg-accent px-3 py-1.5 text-[11px] font-semibold text-on-accent transition hover:bg-accent-soft disabled:cursor-not-allowed disabled:bg-tint/10 disabled:text-muted"
            >
              {isCurrentAction ? "Przetwarzanie..." : "Zainstaluj / Akceptuj"}
            </button>

            <button
              type="button"
              data-testid={`plugin-candidate-reject-btn-${candidate.candidate_id}`}
              disabled={busy}
              onClick={() => void onReject(candidate.candidate_id)}
              className="rounded-lg border border-danger/55 bg-danger/12 px-3 py-1.5 text-[11px] font-semibold text-danger-text transition hover:bg-danger/25 disabled:cursor-not-allowed disabled:opacity-45"
            >
              Odrzuć
            </button>
          </div>
        )}
      </div>
    </article>
  );
}

export function PluginFactoryCard({
  variant = "settings",
  candidatesData,
  loading = false,
  generating = false,
  actionCandidateId = null,
  geminiConfigured = false,
  errorMessage = null,
  feedbackMessage = null,
  onRefresh,
  onGenerate,
  onInstall,
  onReject,
  onOpenSettings,
}: PluginFactoryCardProps) {
  const [goalInput, setGoalInput] = useState("");
  const [pluginNameInput, setPluginNameInput] = useState("");

  const allCandidates = candidatesData?.candidates ?? [];
  const pendingCandidates = allCandidates.filter((c) => c.status === "ready_for_approval");

  // Keep HUD uncluttered when no candidates are awaiting manual approval.
  if (variant === "hud") {
    if (pendingCandidates.length === 0) {
      return null;
    }

    return (
      <section
        data-testid="plugin-factory-hud-card"
        aria-label="Kandydat pluginu gotowy do akceptacji"
        className="aether-tile-enter aether-card w-full space-y-3 border border-accent/70 bg-surface p-4 text-xs text-fg"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1.5 rounded-lg border border-accent/60 bg-accent/25 px-2.5 py-0.5 text-[11px] font-semibold tabular-nums text-accent-pale">
                <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-accent-text" />
                Fabryka Pluginów · Akceptacja ({pendingCandidates.length})
              </span>
            </div>
            <h3 className="text-sm font-semibold text-fg">
              Nowe rozszerzenie przeszło walidację i czeka na Twoją decyzję
            </h3>
          </div>

          {onOpenSettings && (
            <button
              type="button"
              data-testid="plugin-factory-hud-open-settings-btn"
              onClick={onOpenSettings}
              className="rounded-lg shrink-0 border border-edge bg-canvas px-2.5 py-1 text-[11px] font-semibold text-fg/75 transition hover:border-accent-soft/70 hover:text-fg"
            >
              Settings
            </button>
          )}
        </div>

        {errorMessage && (
          <p
            role="alert"
            data-testid="plugin-factory-error-banner"
            className="rounded-lg border border-danger/45 bg-danger/12 px-3 py-2 text-[11px] text-danger-text"
          >
            {errorMessage}
          </p>
        )}

        <div className="space-y-2.5">
          {pendingCandidates.map((candidate) => (
            <CandidateItem
              key={candidate.candidate_id}
              candidate={candidate}
              busy={actionCandidateId !== null || generating}
              isCurrentAction={actionCandidateId === candidate.candidate_id}
              onInstall={onInstall}
              onReject={onReject}
            />
          ))}
        </div>
      </section>
    );
  }

  // Settings variant: generation form + pending & recent candidates.
  const totalCount = candidatesData?.total ?? allCandidates.length;
  const isInitialLoading = loading && candidatesData === null;
  const orderedCandidates = [
    ...pendingCandidates,
    ...allCandidates.filter((c) => c.status !== "ready_for_approval"),
  ];

  const handleGenerateSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleanedGoal = goalInput.trim();
    if (!cleanedGoal || !onGenerate) {
      return;
    }
    const cleanedName = pluginNameInput.trim();
    const payload: PluginFactoryGeneratePayload = {
      goal: cleanedGoal,
      ...(cleanedName ? { plugin_name: cleanedName } : {}),
    };
    const result = await onGenerate(payload);
    if (result !== false) {
      setGoalInput("");
      setPluginNameInput("");
    }
  };

  return (
    <div
      data-testid="plugin-factory-settings-card"
      className="aether-card space-y-4 border border-edge bg-surface p-4 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-[11px] font-semibold tabular-nums text-accent-soft">
            Self-Healing Plugin Factory ({totalCount})
          </h2>
          <p className="mt-1 text-fg/75">
            Generowanie nowych umiejętności z walidacją AST i izolowaną pętlą naprawczą Pytest
            (maks. 3 próby). Kandydaci są pakowani jako{" "}
            <strong>domyślnie wyłączeni (enabled: false)</strong> i wymagają ręcznej akceptacji.
          </p>
        </div>

        {onRefresh && (
          <button
            type="button"
            data-testid="plugin-factory-refresh-btn"
            disabled={loading || generating || actionCandidateId !== null}
            onClick={() => void onRefresh()}
            className="rounded-lg shrink-0 border border-accent/60 bg-accent/20 px-3 py-1.5 text-[11px] font-semibold text-accent-pale transition hover:bg-accent/35 disabled:opacity-50"
          >
            {loading ? "Ładowanie..." : "Odśwież kandydatów"}
          </button>
        )}
      </div>

      {/* Compact plugin generation form */}
      {onGenerate && (
        <form
          data-testid="plugin-factory-generate-form"
          onSubmit={(e) => void handleGenerateSubmit(e)}
          className="space-y-2.5 rounded-lg border border-edge bg-canvas p-3"
        >
          <div className="grid gap-2 @lg:grid-cols-[1fr_180px]">
            <input
              type="text"
              value={goalInput}
              onChange={(e) => setGoalInput(e.target.value)}
              aria-label="Cel nowego pluginu"
              data-testid="plugin-factory-goal-input"
              disabled={generating}
              placeholder="Opisz cel nowego pluginu (np. narzędzie do podsumowania plików CSV)..."
              className="w-full rounded-lg border border-edge bg-surface px-3 py-2 text-xs text-fg placeholder:text-muted focus:border-accent-soft focus:outline-none disabled:opacity-50"
            />
            <input
              type="text"
              value={pluginNameInput}
              onChange={(e) => setPluginNameInput(e.target.value)}
              aria-label="Opcjonalna nazwa pluginu"
              data-testid="plugin-factory-name-input"
              disabled={generating}
              placeholder="Nazwa (opcjonalnie)"
              className="w-full rounded-lg border border-edge bg-surface px-3 py-2 text-xs text-fg placeholder:text-muted focus:border-accent-soft focus:outline-none disabled:opacity-50"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] text-fg/70">
              Generacja kodu: <strong className="font-mono text-accent-text">Gemini API</strong> (z maskowaniem sekretów) · AST i testy <code className="font-mono">python -I</code> lokalnie.
              {!geminiConfigured ? " Skonfiguruj klucz w Ustawienia → AI / Gemini." : ""}
            </span>

            <button
              type="submit"
              data-testid="plugin-factory-generate-btn"
              disabled={generating || !goalInput.trim()}
              className="rounded-lg bg-accent px-3.5 py-1.5 text-[11px] font-semibold text-on-accent transition hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-45"
            >
              {generating ? "Generowanie i testy..." : "Generuj plugin"}
            </button>
          </div>
        </form>
      )}

      {errorMessage && (
        <p
          role="alert"
          data-testid="plugin-factory-error-banner"
          className="rounded-lg border border-danger/45 bg-danger/12 px-3 py-2 text-[11px] text-danger-text"
        >
          {errorMessage}
        </p>
      )}

      {feedbackMessage && (
        <p
          data-testid="plugin-factory-feedback-banner"
          className="rounded-lg border border-ok/45 bg-ok/12 px-3 py-2 text-[11px] text-ok-text"
        >
          {feedbackMessage}
        </p>
      )}

      {isInitialLoading ? (
        <div
          data-testid="plugin-factory-loading-state"
          className="rounded-lg border border-edge bg-canvas p-3 text-center text-muted"
        >
          Ładowanie kandydatów pluginów...
        </div>
      ) : orderedCandidates.length === 0 ? (
        <div
          data-testid="plugin-factory-empty-state"
          className="rounded-lg border border-edge bg-canvas p-3 text-center text-muted"
        >
          Brak wygenerowanych kandydatów pluginów. Opisz cel powyżej, aby zbudować i przetestować
          nową umiejętność w izolowanym sandboxie.
        </div>
      ) : (
        <div data-testid="plugin-factory-candidates-list" className="space-y-3">
          {orderedCandidates.map((candidate) => (
            <CandidateItem
              key={candidate.candidate_id}
              candidate={candidate}
              busy={actionCandidateId !== null || generating}
              isCurrentAction={actionCandidateId === candidate.candidate_id}
              onInstall={onInstall}
              onReject={onReject}
            />
          ))}
        </div>
      )}
    </div>
  );
}
