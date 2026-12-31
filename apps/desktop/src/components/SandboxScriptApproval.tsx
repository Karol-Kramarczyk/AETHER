import { useState } from "react";
import type { ApprovalRequestRecord, RiskLevel } from "../types/system";
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from "./settings/ui";

export const SANDBOX_EPHEMERAL_SCRIPT_TOOL = "sandbox.run_ephemeral_script";

export interface SandboxScriptApprovalProps {
  approval: ApprovalRequestRecord;
  stepContextLabel?: string | null;
  decidingApproval: boolean;
  onApprove: (approvalId: string) => void;
  onDeny: (approvalId: string) => void;
}

interface RiskBadgeMeta {
  label: string;
  className: string;
}

function getRiskBadgeMeta(riskLevel: RiskLevel): RiskBadgeMeta {
  if (riskLevel === "R3") {
    return {
      label: "R3 — Modyfikacja plików",
      className: "border border-danger/45 bg-danger/15 text-danger-text",
    };
  }
  if (riskLevel === "R2") {
    return {
      label: "R2 — Tylko odczyt",
      className: "border border-warn/40 bg-warn/15 text-warn-text",
    };
  }
  return {
    label: `Poziom ${riskLevel}`,
    className: "border border-edge bg-tint/10 text-fg/85",
  };
}

export function parseTwoLineSummary(summaryArg: unknown, expectedEffect: string): string[] {
  const raw =
    typeof summaryArg === "string" && summaryArg.trim().length > 0
      ? summaryArg
      : expectedEffect;

  const lines = raw
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0);

  if (lines.length === 0) {
    return ["Jednorazowy skrypt Python w izolowanym sandboxie."];
  }

  return lines.slice(0, 2);
}

function extractScriptCode(args: Record<string, unknown>): string {
  if (typeof args.code === "string") {
    return args.code;
  }
  if (typeof args.script === "string") {
    return args.script;
  }
  return "";
}

function extractTimeoutSeconds(args: Record<string, unknown>): number | null {
  const value = args.timeout_seconds;
  if (typeof value === "number" && Number.isFinite(value) && value > 0) {
    return value;
  }
  return null;
}

function extractWorkingSubdir(args: Record<string, unknown>): string | null {
  const value = args.working_subdir;
  if (typeof value === "string" && value.trim().length > 0) {
    return value.trim();
  }
  return null;
}

function formatPolishLineCount(count: number): string {
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (count === 1) {
    return "1 linia";
  }
  if (mod10 >= 2 && mod10 <= 4 && !(mod100 >= 12 && mod100 <= 14)) {
    return `${count} linie`;
  }
  return `${count} linii`;
}

export function SandboxScriptApproval({
  approval,
  stepContextLabel = null,
  decidingApproval,
  onApprove,
  onDeny,
}: SandboxScriptApprovalProps) {
  const [codeExpanded, setCodeExpanded] = useState(true);

  const riskBadge = getRiskBadgeMeta(approval.risk_level);
  const summaryLines = parseTwoLineSummary(approval.arguments?.summary, approval.expected_effect);
  const code = extractScriptCode(approval.arguments ?? {});
  const codeLines = code.length > 0 ? code.replace(/\r\n/g, "\n").split("\n") : [];
  const timeoutSeconds = extractTimeoutSeconds(approval.arguments ?? {});
  const workingSubdir = extractWorkingSubdir(approval.arguments ?? {});

  const resourcesDisplay =
    approval.target_resources.length > 0
      ? approval.target_resources.join(", ")
      : workingSubdir ?? "Katalog roboczy AETHER";

  const previewId = `sandbox-code-preview-${approval.id}`;

  return (
    <div
      data-testid="approval-prompt"
      data-approval-kind="sandbox-script"
      className="aether-panel-enter mt-4 space-y-4 rounded-xl bg-warn/8 p-4 text-xs text-fg"
    >
      {/* Header & security badges */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11px] font-semibold text-fg">
            Potrzebna Twoja zgoda · Skrypt Python
            {stepContextLabel ? ` · ${stepContextLabel}` : ""}
          </span>
          <span
            data-testid="sandbox-risk-badge"
            className={`rounded-lg px-2.5 py-0.5 text-[11px] font-semibold ${riskBadge.className}`}
          >
            {riskBadge.label}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <span
            data-testid="sandbox-isolation-badge"
            className="inline-flex items-center gap-1.5 rounded-lg border border-accent/55 bg-accent/20 px-2.5 py-0.5 text-[11px] font-semibold text-accent-pale"
          >
            <span
              aria-hidden="true"
              className="h-1.5 w-1.5 rounded-full bg-accent-soft"
            />
            Python -I Sandbox · brak sieci
          </span>
          {timeoutSeconds !== null && (
            <span className="rounded-lg border border-edge bg-canvas px-2 py-0.5 text-[11px] tabular-nums text-fg/75">
              Limit: {timeoutSeconds} s
            </span>
          )}
        </div>
      </div>

      {/* Mandatory 2-line summary */}
      <div data-testid="sandbox-script-summary" className="space-y-0.5 leading-relaxed">
        {summaryLines.map((line, index) => (
          <p key={index} className="line-clamp-2">
            {line}
          </p>
        ))}
      </div>

      {/* Collapsible full code preview */}
      <div className="overflow-hidden rounded-lg border border-edge bg-canvas">
        <button
          type="button"
          data-testid="sandbox-code-toggle"
          aria-expanded={codeExpanded}
          aria-controls={previewId}
          onClick={() => setCodeExpanded((prev) => !prev)}
          className="flex w-full items-center justify-between gap-2 bg-surface px-3 py-2 text-left text-[11px] font-semibold text-fg/90 transition lit-accent/15 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-accent-soft"
        >
          <span className="flex items-center gap-2">
            <span className="font-mono text-accent-soft" aria-hidden="true">
              {codeExpanded ? "▾" : "▸"}
            </span>
            <span>
              Podgląd kodu Python{" "}
              <span className="tabular-nums text-muted">
                ({formatPolishLineCount(codeLines.length)})
              </span>
            </span>
          </span>
          <span className="text-accent-text">
            {codeExpanded ? "Zwiń kod" : "Rozwiń kod"}
          </span>
        </button>

        {codeExpanded && (
          <pre
            id={previewId}
            data-testid="sandbox-code-preview"
            className="max-h-60 overflow-auto whitespace-normal border-t border-edge bg-canvas p-2.5 font-mono text-[11px] leading-5 text-fg"
          >
            {codeLines.length > 0 ? (
              <code className="block min-w-max">
                {codeLines.map((line, index) => (
                  <span
                    key={index}
                    data-line-number={index + 1}
                    className="flex items-baseline gap-3"
                  >
                    <span
                      aria-hidden="true"
                      className="w-7 shrink-0 select-none text-right tabular-nums text-accent-soft/65"
                    >
                      {index + 1}
                    </span>
                    <span className="whitespace-pre text-fg/95">
                      {line.length > 0 ? line : " "}
                    </span>
                  </span>
                ))}
              </code>
            ) : (
              <span className="text-muted">(Brak kodu skryptu do podglądu)</span>
            )}
          </pre>
        )}
      </div>

      {/* Target directory / resources & safety metadata */}
      <dl className="space-y-1 text-[11px] text-fg/80">
        <div>
          <dt className="inline text-[11px] text-muted">
            Katalog roboczy / zasoby:{" "}
          </dt>
          <dd
            data-testid="sandbox-target-resources"
            className="inline break-all font-mono text-accent-text"
          >
            {resourcesDisplay}
          </dd>
        </div>
        {workingSubdir && !resourcesDisplay.includes(workingSubdir) && (
          <div>
            <dt className="inline text-[11px] text-muted">
              Podkatalog:{" "}
            </dt>
            <dd className="inline break-all font-mono text-fg/90">{workingSubdir}</dd>
          </div>
        )}
        <div className="flex flex-wrap gap-4 pt-0.5 text-muted">
          <span>
            Odwracalność:{" "}
            <strong className="text-fg">
              {approval.reversible ? "Odwracalne" : "Nieodwracalne"}
            </strong>
          </span>
          <span>
            Dane zewnętrzne:{" "}
            <strong className="text-fg">
              {approval.sends_data_externally ? "Wysyła poza komputer" : "Wyłącznie lokalnie"}
            </strong>
          </span>
        </div>
      </dl>

      {/* Approve / Deny actions */}
      <div className="flex flex-wrap gap-2 border-t border-edge pt-2.5">
        <button
          type="button"
          data-testid="approve-button"
          disabled={decidingApproval}
          onClick={() => onApprove(approval.id)}
          className={PRIMARY_BUTTON}
        >
          {decidingApproval ? "Przetwarzanie..." : "Zatwierdź"}
        </button>
        <button
          type="button"
          data-testid="deny-button"
          disabled={decidingApproval}
          onClick={() => onDeny(approval.id)}
          className={SECONDARY_BUTTON}
        >
          Odrzuć
        </button>
      </div>
    </div>
  );
}
