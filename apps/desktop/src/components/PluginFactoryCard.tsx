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
  heavyBrainAvailable?: boolean;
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
  ready_for_approval: "bg-[#9275E8]/25 text-[#D4C7FC] ring-1 ring-[#9275E8]/45",
  installed: "bg-[#5AC89A]/20 text-[#7FDAB3] ring-1 ring-[#5AC89A]/35",
  rejected: "bg-white/10 text-[#F2F2F5]/65",
  failed: "bg-[#E05A6D]/20 text-[#F4A6B0] ring-1 ring-[#E05A6D]/40",
};

function getRiskBadgeStyle(riskLevel: string): string {
  switch (riskLevel) {
    case "R3":
    case "R4":
      return "border border-[#E05A6D]/45 bg-[#E05A6D]/15 text-[#F4A6B0]";
    case "R2":
      return "border border-[#E5A93C]/40 bg-[#E5A93C]/15 text-[#F7DC9E]";
    case "R1":
      return "border border-[#7AA7E8]/40 bg-[#7AA7E8]/15 text-[#A7C7F5]";
    case "R0":
    default:
      return "border border-[#9275E8]/40 bg-[#9275E8]/20 text-[#C5B4FA]";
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
      className="space-y-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3.5 text-xs"
    >
      {/* Header: title, plugin_id, version, manifest version, risk & status */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <h3
              data-testid={`plugin-candidate-name-${candidate.candidate_id}`}
              className="text-sm font-semibold text-[#F2F2F5]"
            >
              {candidate.name}
            </h3>
            <code className="rounded-[2px] border border-white/10 bg-[#13151B] px-1.5 py-0.5 font-mono text-[10px] text-[#C5B4FA]">
              {candidate.plugin_id}
            </code>
            <span
              data-testid={`plugin-candidate-manifest-${candidate.candidate_id}`}
              className="font-mono text-[10px] uppercase tracking-[0.1em] tabular-nums text-[#F2F2F5]/55"
            >
              v{candidate.version} · Manifest {candidate.manifest_version}
            </span>
          </div>
          <p className="text-[#F2F2F5]/75">{candidate.description}</p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <span
            data-testid={`plugin-candidate-risk-${candidate.candidate_id}`}
            className={`rounded-[2px] px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-[0.14em] ${getRiskBadgeStyle(candidate.risk_level)}`}
          >
            {candidate.risk_level}
          </span>
          <span
            data-testid={`plugin-candidate-status-${candidate.candidate_id}`}
            className={`rounded-[2px] px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] ${CANDIDATE_STATUS_STYLE[candidate.status]}`}
          >
            {CANDIDATE_STATUS_LABEL[candidate.status]}
          </span>
        </div>
      </div>

      {/* Verification badges: AST, Pytest, Attempts, Heavy Brain */}
      <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.12em]">
        <span
          data-testid={`plugin-candidate-ast-${candidate.candidate_id}`}
          className={`inline-flex items-center gap-1 rounded-[2px] border px-2 py-0.5 font-semibold ${
            candidate.ast_passed
              ? "border-[#5AC89A]/45 bg-[#5AC89A]/15 text-[#7FDAB3]"
              : "border-[#E05A6D]/50 bg-[#E05A6D]/15 text-[#F4A6B0]"
          }`}
        >
          <span aria-hidden="true">{candidate.ast_passed ? "✓" : "✕"}</span>
          {candidate.ast_passed ? "AST OK" : "AST Błąd"}
        </span>

        <span
          data-testid={`plugin-candidate-pytest-${candidate.candidate_id}`}
          className={`inline-flex items-center gap-1 rounded-[2px] border px-2 py-0.5 font-semibold ${
            candidate.tests_passed
              ? "border-[#7AA7E8]/50 bg-[#7AA7E8]/15 text-[#A7C7F5]"
              : "border-[#E05A6D]/50 bg-[#E05A6D]/15 text-[#F4A6B0]"
          }`}
        >
          <span aria-hidden="true">{candidate.tests_passed ? "✓" : "✕"}</span>
          {candidate.tests_passed ? "Pytest OK" : "Pytest Błąd"}
        </span>

        <span
          data-testid={`plugin-candidate-attempts-${candidate.candidate_id}`}
          className="rounded-[2px] border border-white/15 bg-[#13151B] px-2 py-0.5 tabular-nums text-[#F2F2F5]/85"
        >
          Próby: {candidate.attempts_used}/{candidate.max_attempts}
        </span>

        {candidate.used_heavy_brain && (
          <span
            data-testid={`plugin-candidate-heavy-brain-${candidate.candidate_id}`}
            className="rounded-[2px] border border-[#E5A93C]/45 bg-[#E5A93C]/12 px-2 py-0.5 font-semibold text-[#F2C97D]"
          >
            Heavy Brain (Gemini)
          </span>
        )}
      </div>

      {/* Zero self-activation notice */}
      {!candidate.enabled && (
        <p
          data-testid={`plugin-candidate-disabled-notice-${candidate.candidate_id}`}
          className="rounded-[3px] border border-[#7B3FE4]/35 border-l-2 border-l-[#9275E8] bg-[#13151B] px-2.5 py-1.5 text-[11px] text-[#F2F2F5]/75"
        >
          <strong className="font-mono text-[10px] uppercase tracking-[0.1em] text-[#C5B4FA]">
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
          className="rounded-[3px] border border-[#E05A6D]/45 bg-[#E05A6D]/10 px-3 py-2 text-[11px] text-[#F4A6B0]"
        >
          {candidate.error}
        </p>
      )}

      {/* Expandable code / tests / manifest preview */}
      <div className="overflow-hidden rounded-[3px] border border-white/15 bg-[#13151B]">
        <button
          type="button"
          data-testid={`plugin-candidate-code-toggle-${candidate.candidate_id}`}
          aria-expanded={codeExpanded}
          aria-controls={codePanelId}
          onClick={() => setCodeExpanded((prev) => !prev)}
          className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/85 transition hover:bg-[#7B3FE4]/15"
        >
          <span className="flex items-center gap-1.5">
            <span aria-hidden="true" className="font-mono text-[#9275E8]">
              {codeExpanded ? "▾" : "▸"}
            </span>
            <span>Podgląd kodu i manifestu</span>
          </span>
          <span className="text-[#C5B4FA]">{codeExpanded ? "Zwiń kod" : "Rozwiń kod"}</span>
        </button>

        {codeExpanded && (
          <div id={codePanelId} className="space-y-2 border-t border-white/10 bg-[#0A0B0E] p-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                data-testid={`plugin-candidate-tab-code-${candidate.candidate_id}`}
                onClick={() => setActiveTab("code")}
                className={`rounded-[2px] border px-2 py-0.5 font-mono text-[10px] transition ${
                  activeTab === "code"
                    ? "border-[#9275E8]/60 bg-[#7B3FE4]/25 text-[#D4C7FC]"
                    : "border-white/10 bg-[#13151B] text-[#F2F2F5]/65 hover:text-[#F2F2F5]"
                }`}
              >
                plugin.py
              </button>
              {hasTestCode && (
                <button
                  type="button"
                  data-testid={`plugin-candidate-tab-tests-${candidate.candidate_id}`}
                  onClick={() => setActiveTab("tests")}
                  className={`rounded-[2px] border px-2 py-0.5 font-mono text-[10px] transition ${
                    activeTab === "tests"
                      ? "border-[#9275E8]/60 bg-[#7B3FE4]/25 text-[#D4C7FC]"
                      : "border-white/10 bg-[#13151B] text-[#F2F2F5]/65 hover:text-[#F2F2F5]"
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
                  className={`rounded-[2px] border px-2 py-0.5 font-mono text-[10px] transition ${
                    activeTab === "manifest"
                      ? "border-[#9275E8]/60 bg-[#7B3FE4]/25 text-[#D4C7FC]"
                      : "border-white/10 bg-[#13151B] text-[#F2F2F5]/65 hover:text-[#F2F2F5]"
                  }`}
                >
                  manifest.json
                </button>
              )}
            </div>

            <pre
              data-testid={`plugin-candidate-code-preview-${candidate.candidate_id}`}
              className="max-h-56 overflow-auto whitespace-pre rounded-[2px] border border-white/10 bg-[#13151B] p-2.5 font-mono text-[11px] leading-relaxed text-[#F2F2F5]/90"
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
            className="font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/60 transition hover:text-[#C5B4FA]"
          >
            {attemptsExpanded ? "▾ Ukryj" : "▸ Pokaż"} przebieg pętli naprawczej (
            {candidate.attempts.length})
          </button>

          {attemptsExpanded && (
            <ul
              data-testid={`plugin-candidate-attempts-list-${candidate.candidate_id}`}
              className="space-y-1.5 rounded-[3px] border border-white/10 bg-[#13151B] p-2.5 text-[11px]"
            >
              {candidate.attempts.map((attempt) => (
                <li
                  key={`${candidate.candidate_id}-attempt-${attempt.attempt}`}
                  className="space-y-1 rounded-[2px] border border-white/10 bg-[#0A0B0E] p-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-medium text-[#F2F2F5]">
                      Próba #{attempt.attempt} · AST: {attempt.ast_valid ? "OK" : "Błąd"} · Pytest:{" "}
                      {attempt.tests_passed ? "OK" : "Błąd"}
                    </span>
                    <span className="font-mono text-[10px] tabular-nums text-[#F2F2F5]/50">
                      {Math.round(attempt.duration_ms)} ms
                      {attempt.returncode !== null ? ` · kod ${attempt.returncode}` : ""}
                    </span>
                  </div>
                  {attempt.ast_issues.length > 0 && (
                    <p className="text-[#F4A6B0]">AST: {attempt.ast_issues.join("; ")}</p>
                  )}
                  {attempt.traceback_excerpt.trim().length > 0 && (
                    <pre className="max-h-24 overflow-auto whitespace-pre-wrap rounded-[2px] bg-[#13151B] p-1.5 font-mono text-[10px] text-[#F7DC9E]">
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
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-2.5">
        <span className="font-mono text-[10px] uppercase tracking-[0.1em] tabular-nums text-[#F2F2F5]/45">
          Utworzono: {formatTimestamp(candidate.created_at)}
        </span>

        {isPendingApproval && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid={`plugin-candidate-install-btn-${candidate.candidate_id}`}
              disabled={busy || !canInstall}
              onClick={() => void onInstall(candidate.candidate_id)}
              className="aether-cut-sm bg-[#7B3FE4] px-3 py-1.5 font-mono text-[10px] font-bold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:bg-[#9275E8] disabled:cursor-not-allowed disabled:bg-white/10 disabled:text-[#F2F2F5]/40"
            >
              {isCurrentAction ? "Przetwarzanie..." : "Zainstaluj / Akceptuj"}
            </button>

            <button
              type="button"
              data-testid={`plugin-candidate-reject-btn-${candidate.candidate_id}`}
              disabled={busy}
              onClick={() => void onReject(candidate.candidate_id)}
              className="aether-cut-sm border border-[#E05A6D]/55 bg-[#E05A6D]/12 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/25 disabled:cursor-not-allowed disabled:opacity-45"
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
  heavyBrainAvailable = false,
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
  const [useHeavyBrain, setUseHeavyBrain] = useState(false);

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
        className="aether-tile-enter aether-tactical-panel aether-chamfer w-full space-y-3 border border-[#7B3FE4]/70 bg-[#13151B] p-4 text-xs text-[#F2F2F5]"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1.5 rounded-[2px] border border-[#7B3FE4]/60 bg-[#7B3FE4]/25 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] tabular-nums text-[#D4C7FC]">
                <span aria-hidden="true" className="h-1.5 w-1.5 rotate-45 bg-[#C5B4FA]" />
                Fabryka Pluginów · Akceptacja ({pendingCandidates.length})
              </span>
            </div>
            <h3 className="text-sm font-semibold text-[#F2F2F5]">
              Nowe rozszerzenie przeszło walidację i czeka na Twoją decyzję
            </h3>
          </div>

          {onOpenSettings && (
            <button
              type="button"
              data-testid="plugin-factory-hud-open-settings-btn"
              onClick={onOpenSettings}
              className="aether-cut-sm shrink-0 border border-white/15 bg-[#0A0B0E] px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/75 transition hover:border-[#9275E8]/70 hover:text-[#F2F2F5]"
            >
              Settings
            </button>
          )}
        </div>

        {errorMessage && (
          <p
            role="alert"
            data-testid="plugin-factory-error-banner"
            className="rounded-[3px] border border-[#E05A6D]/45 bg-[#E05A6D]/12 px-3 py-2 text-[11px] text-[#F4A6B0]"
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
      ...(useHeavyBrain ? { use_heavy_brain: true } : {}),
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
      className="aether-tactical-panel aether-chamfer space-y-4 border border-white/15 bg-[#13151B] p-4 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] tabular-nums text-[#9275E8]">
            Self-Healing Plugin Factory ({totalCount})
          </h2>
          <p className="mt-1 text-[#F2F2F5]/75">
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
            className="aether-cut-sm shrink-0 border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#D4C7FC] transition hover:bg-[#7B3FE4]/35 disabled:opacity-50"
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
          className="space-y-2.5 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3"
        >
          <div className="grid gap-2 sm:grid-cols-[1fr_180px]">
            <input
              type="text"
              value={goalInput}
              onChange={(e) => setGoalInput(e.target.value)}
              aria-label="Cel nowego pluginu"
              data-testid="plugin-factory-goal-input"
              disabled={generating}
              placeholder="Opisz cel nowego pluginu (np. narzędzie do podsumowania plików CSV)..."
              className="w-full rounded-[3px] border border-white/15 bg-[#13151B] px-3 py-2 text-xs text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:border-[#9275E8] focus:outline-none disabled:opacity-50"
            />
            <input
              type="text"
              value={pluginNameInput}
              onChange={(e) => setPluginNameInput(e.target.value)}
              aria-label="Opcjonalna nazwa pluginu"
              data-testid="plugin-factory-name-input"
              disabled={generating}
              placeholder="Nazwa (opcjonalnie)"
              className="w-full rounded-[3px] border border-white/15 bg-[#13151B] px-3 py-2 text-xs text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:border-[#9275E8] focus:outline-none disabled:opacity-50"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="inline-flex cursor-pointer items-center gap-2 text-[11px] text-[#F2F2F5]/80">
              <input
                type="checkbox"
                data-testid="plugin-factory-heavy-brain-toggle"
                checked={useHeavyBrain}
                disabled={generating}
                onChange={(e) => setUseHeavyBrain(e.target.checked)}
                className="h-3.5 w-3.5 rounded-[2px] border-white/20 bg-[#13151B] accent-[#7B3FE4]"
              />
              <span>
                Użyj Heavy Brain (Gemini ·{" "}
                <strong className="font-mono text-[#F2C97D]">wymaga zgody R2</strong>
                {!heavyBrainAvailable ? " · skonfiguruj klucz API" : ""})
              </span>
            </label>

            <button
              type="submit"
              data-testid="plugin-factory-generate-btn"
              disabled={generating || !goalInput.trim()}
              className="aether-cut-sm bg-[#7B3FE4] px-3.5 py-1.5 font-mono text-[10px] font-bold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:bg-[#9275E8] disabled:cursor-not-allowed disabled:opacity-45"
            >
              {generating ? "Generowanie i testy..." : "Generuj plugin"}
            </button>
          </div>

          {useHeavyBrain && (
            <p
              data-testid="plugin-factory-heavy-brain-note"
              className="rounded-[3px] border border-[#E5A93C]/35 bg-[#E5A93C]/10 px-2.5 py-1.5 text-[11px] text-[#F2C97D]"
            >
              Tryb Heavy Brain wymaga jawnej zgody R2 (wysyłka zsanetyzowanego opisu celu poza
              127.0.0.1). Walidacja AST, testy Pytest i pakowanie odbywają się w 100% lokalnie.
            </p>
          )}
        </form>
      )}

      {errorMessage && (
        <p
          role="alert"
          data-testid="plugin-factory-error-banner"
          className="rounded-[3px] border border-[#E05A6D]/45 bg-[#E05A6D]/12 px-3 py-2 text-[11px] text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}

      {feedbackMessage && (
        <p
          data-testid="plugin-factory-feedback-banner"
          className="rounded-[3px] border border-[#5AC89A]/45 bg-[#5AC89A]/12 px-3 py-2 text-[11px] text-[#BFEFD9]"
        >
          {feedbackMessage}
        </p>
      )}

      {isInitialLoading ? (
        <div
          data-testid="plugin-factory-loading-state"
          className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-center text-[#F2F2F5]/55"
        >
          Ładowanie kandydatów pluginów...
        </div>
      ) : orderedCandidates.length === 0 ? (
        <div
          data-testid="plugin-factory-empty-state"
          className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-center text-[#F2F2F5]/50"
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
