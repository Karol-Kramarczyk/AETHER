import { useCallback, useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { AuditData, RiskLevelId, TaskRecord } from "../../types/system";
import { SECONDARY_BUTTON } from "../settings/ui";
import { formatTimestamp } from "../TaskTile";

const LEVELS: RiskLevelId[] = ["R0", "R1", "R2", "R3", "R4"];

const DECISIONS: Record<string, string> = {
  allowed: "Wykonane",
  allowed_r1: "Wykonane",
  approval_requested: "Pytanie o zgodę",
  approval_granted: "Zgoda",
  approval_denied: "Odmowa użytkownika",
  blocked_r4: "Zablokowane na stałe",
};

const blocked = (decision: string) => decision.startsWith("blocked") || decision === "approval_denied";

/** What the tools did, what was stopped and what can still be undone. */
export function AuditView({ transport, onTask }: { transport: AetherTransport; onTask: (task: TaskRecord) => void }) {
  const [risk, setRisk] = useState<RiskLevelId | undefined>(undefined);
  const [data, setData] = useState<AuditData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [undoing, setUndoing] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await transport.getAudit!(risk));
      setError(null);
    } catch (err) {
      setError(errorText(err, "Nie udało się wczytać dziennika."));
    }
  }, [risk, transport]);
  useEffect(() => void load(), [load]);

  const undo = async (id: "files" | "layout") => {
    setUndoing(true);
    setNotice(null);
    setError(null);
    try {
      const run = await transport.undoOperation!(id);
      if (run.task) {
        // Moving files back is R2: the consent is given where all the others are.
        onTask(run.task);
        return;
      }
      setNotice(typeof run.result?.summary === "string" ? run.result.summary : "Cofnięto.");
      await load();
    } catch (err) {
      setError(errorText(err, "Nie udało się cofnąć tej operacji."));
    } finally {
      setUndoing(false);
    }
  };

  const chip = (label: string, value: RiskLevelId | undefined, count?: number) => (
    <button
      key={label}
      type="button"
      aria-pressed={risk === value}
      onClick={() => setRisk(value)}
      className={`rounded-full border px-3 py-1.5 tabular-nums ${risk === value ? "border-edge-strong bg-tint/10 text-fg" : "border-edge text-muted lit-tint/5 hover:text-fg"}`}
    >
      {label}
      {count !== undefined && <span className="ml-1.5 opacity-70">{count}</span>}
    </button>
  );
  return (
    <div data-testid="audit-view" className="aether-panel-enter min-h-0 w-full flex-1 overflow-y-auto px-5 py-6 text-xs">
      <div className="mx-auto w-full max-w-4xl space-y-5">
        <dl className="grid grid-cols-2 gap-4">
          <div className="aether-card bg-surface p-4">
            <dt className="text-muted">Zablokowane próby R4</dt>
            <dd data-testid="audit-blocked" className="mt-1 text-2xl font-semibold tabular-nums">
              {data?.blocked_r4 ?? "–"}
            </dd>
          </div>
          <div className="aether-card bg-surface p-4">
            <dt className="text-muted">Ukryte sekrety</dt>
            <dd data-testid="audit-masked" className="mt-1 text-2xl font-semibold tabular-nums">
              {data?.masked_secrets ?? "–"}
            </dd>
          </div>
        </dl>

        <section aria-label="Cofanie zmian" className="aether-card space-y-2 bg-surface p-4">
          <h3 className="text-muted">Cofanie zmian</h3>
          {data?.undo.length ? (
            data.undo.map((item) => (
              <div key={item.id} className="flex items-center justify-between gap-3">
                <span className="min-w-0 truncate">
                  {item.id === "files" ? "Ostatnie porządkowanie folderu" : "Ostatnia zmiana układu okien"}
                  {item.id === "files" && item.target && <span className="ml-2 text-muted">{item.target}</span>}
                  <span className="ml-2 text-muted">{item.risk}</span>
                </span>
                <button type="button" disabled={undoing} onClick={() => void undo(item.id)} className={SECONDARY_BUTTON}>
                  Cofnij
                </button>
              </div>
            ))
          ) : (
            <p className="text-muted">Nie ma nic do cofnięcia. Lista przetrwa ponowne uruchomienie AETHER-a.</p>
          )}
        </section>

        {notice && (
          <p role="status" className="text-ok-text">
            {notice}
          </p>
        )}
        {error && (
          <p role="alert" className="rounded-lg bg-danger/12 px-3 py-2 text-danger-text">
            {error}
          </p>
        )}

        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Poziom ryzyka">
          {chip("Wszystkie", undefined)}
          {LEVELS.map((level) => chip(level, level, data?.levels[level]))}
          <button type="button" onClick={() => void load()} className="ml-auto text-muted hover:text-fg">
            Odśwież
          </button>
        </div>

        <ol className="divide-y divide-edge">
          {(data?.events ?? []).map((item) => (
            <li key={item.id} data-testid="audit-event" className="grid grid-cols-[2rem_minmax(0,1fr)_auto] gap-x-3 py-2.5">
              <span className="font-mono text-muted">{item.risk_level ?? "–"}</span>
              <span className="min-w-0">
                <span className="font-mono" data-no-i18n="">
                  {item.tool_name ?? "aether"}
                </span>
                {item.reason && <span className="mt-0.5 block leading-relaxed break-words text-muted">{item.reason}</span>}
              </span>
              <span className="text-right">
                <span className={blocked(item.decision) ? "text-danger-text" : ""}>
                  {DECISIONS[item.decision] ?? (item.decision.startsWith("allowed") ? "Wykonane" : item.decision.startsWith("blocked") ? "Zablokowane" : item.decision)}
                </span>
                <time className="mt-0.5 block text-muted tabular-nums">{formatTimestamp(item.created_at)}</time>
              </span>
            </li>
          ))}
        </ol>
        {data && data.events.length === 0 && <p className="text-muted">Brak wpisów dla tego poziomu.</p>}
      </div>
    </div>
  );
}
