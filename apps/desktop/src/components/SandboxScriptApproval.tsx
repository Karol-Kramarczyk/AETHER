import { useState } from "react";
import type { ApprovalRequestRecord, RiskLevel } from "../types/system";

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
      className: "border border-[#E05A6D]/45 bg-[#E05A6D]/15 text-[#F4A6B0]",
    };
  }
  if (riskLevel === "R2") {
    return {
      label: "R2 — Tylko odczyt",
      className: "border border-[#E5A93C]/40 bg-[#E5A93C]/15 text-[#F7DC9E]",
    };
  }
  return {
    label: `Poziom ${riskLevel}`,
    className: "border border-white/15 bg-white/10 text-[#F2F2F5]/85",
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
      className="mt-4 space-y-3 rounded-[3px] border border-[#7B3FE4]/60 border-l-2 border-l-[#9275E8] bg-[#181A22] p-3.5 text-xs text-[#F2F2F5]"
    >
      {/* Header & security badges */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono text-[11px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]">
            Wymagana zgoda · Skrypt Python
            {stepContextLabel ? ` · ${stepContextLabel}` : ""}
          </span>
          <span
            data-testid="sandbox-risk-badge"
            className={`rounded-[2px] px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase tracking-[0.14em] ${riskBadge.className}`}
          >
            {riskBadge.label}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <span
            data-testid="sandbox-isolation-badge"
            className="inline-flex items-center gap-1.5 rounded-[2px] border border-[#7B3FE4]/55 bg-[#7B3FE4]/20 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#D4C7FC]"
          >
            <span
              aria-hidden="true"
              className="h-1.5 w-1.5 rotate-45 bg-[#9275E8]"
            />
            Python -I Sandbox · brak sieci
          </span>
          {timeoutSeconds !== null && (
            <span className="rounded-[2px] border border-white/15 bg-[#0A0B0E] px-2 py-0.5 font-mono text-[10px] uppercase tracking-[0.1em] tabular-nums text-[#F2F2F5]/75">
              Limit: {timeoutSeconds} s
            </span>
          )}
        </div>
      </div>

      {/* Mandatory 2-line summary */}
      <div className="rounded-[3px] border border-[#7B3FE4]/35 bg-[#0A0B0E] px-3 py-2">
        <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
          Podsumowanie działania
        </p>
        <div
          data-testid="sandbox-script-summary"
          className="mt-1 space-y-0.5 text-xs leading-relaxed text-[#F2F2F5]/95"
        >
          {summaryLines.map((line, index) => (
            <p key={index} className="line-clamp-2">
              {line}
            </p>
          ))}
        </div>
      </div>

      {/* Collapsible full code preview */}
      <div className="overflow-hidden rounded-[3px] border border-[#7B3FE4]/40 bg-[#0A0B0E]">
        <button
          type="button"
          data-testid="sandbox-code-toggle"
          aria-expanded={codeExpanded}
          aria-controls={previewId}
          onClick={() => setCodeExpanded((prev) => !prev)}
          className="flex w-full items-center justify-between gap-2 bg-[#13151B] px-3 py-2 text-left font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/90 transition hover:bg-[#7B3FE4]/15 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#9275E8]"
        >
          <span className="flex items-center gap-2">
            <span className="font-mono text-[#9275E8]" aria-hidden="true">
              {codeExpanded ? "▾" : "▸"}
            </span>
            <span>
              Podgląd kodu Python{" "}
              <span className="tabular-nums text-[#F2F2F5]/55">
                ({formatPolishLineCount(codeLines.length)})
              </span>
            </span>
          </span>
          <span className="text-[#C5B4FA]">
            {codeExpanded ? "Zwiń kod" : "Rozwiń kod"}
          </span>
        </button>

        {codeExpanded && (
          <pre
            id={previewId}
            data-testid="sandbox-code-preview"
            className="max-h-60 overflow-auto whitespace-normal border-t border-[#7B3FE4]/30 bg-[#0A0B0E] p-2.5 font-mono text-[11px] leading-5 text-[#F2F2F5]"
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
                      className="w-7 shrink-0 select-none text-right tabular-nums text-[#9275E8]/65"
                    >
                      {index + 1}
                    </span>
                    <span className="whitespace-pre text-[#F2F2F5]/95">
                      {line.length > 0 ? line : " "}
                    </span>
                  </span>
                ))}
              </code>
            ) : (
              <span className="text-[#F2F2F5]/50">(Brak kodu skryptu do podglądu)</span>
            )}
          </pre>
        )}
      </div>

      {/* Target directory / resources & safety metadata */}
      <dl className="space-y-1 text-[11px] text-[#F2F2F5]/80">
        <div>
          <dt className="inline font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/55">
            Katalog roboczy / zasoby:{" "}
          </dt>
          <dd
            data-testid="sandbox-target-resources"
            className="inline break-all font-mono text-[#C5B4FA]"
          >
            {resourcesDisplay}
          </dd>
        </div>
        {workingSubdir && !resourcesDisplay.includes(workingSubdir) && (
          <div>
            <dt className="inline font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/55">
              Podkatalog:{" "}
            </dt>
            <dd className="inline break-all font-mono text-[#F2F2F5]/90">{workingSubdir}</dd>
          </div>
        )}
        <div className="flex flex-wrap gap-4 pt-0.5 text-[#F2F2F5]/65">
          <span>
            Odwracalność:{" "}
            <strong className="text-[#F2F2F5]">
              {approval.reversible ? "Odwracalne" : "Nieodwracalne"}
            </strong>
          </span>
          <span>
            Dane zewnętrzne:{" "}
            <strong className="text-[#F2F2F5]">
              {approval.sends_data_externally ? "Wysyła poza komputer" : "Wyłącznie lokalnie"}
            </strong>
          </span>
        </div>
      </dl>

      {/* Approve / Deny actions */}
      <div className="flex flex-wrap gap-2 border-t border-white/10 pt-2.5">
        <button
          type="button"
          data-testid="approve-button"
          disabled={decidingApproval}
          onClick={() => onApprove(approval.id)}
          className="aether-cut-sm bg-[#7B3FE4] px-3.5 py-1.5 font-mono text-[11px] font-bold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:bg-[#9275E8] disabled:opacity-50"
        >
          {decidingApproval ? "Przetwarzanie..." : "Zatwierdź"}
        </button>
        <button
          type="button"
          data-testid="deny-button"
          disabled={decidingApproval}
          onClick={() => onDeny(approval.id)}
          className="aether-cut-sm border border-[#E05A6D]/55 bg-[#0A0B0E] px-3.5 py-1.5 font-mono text-[11px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/20 disabled:opacity-50"
        >
          Odrzuć
        </button>
      </div>
    </div>
  );
}
