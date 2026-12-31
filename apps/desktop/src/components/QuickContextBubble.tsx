import type { QuickContextResult, TaskRecord } from "../types/system";
import { ConsentRows } from "./ConsentRows";
import { CloseIcon } from "./icons";

export interface QuickContextView {
  busy: boolean;
  result: QuickContextResult | null;
  error: string | null;
}

/** The verdict on the clipboard: what it is, found locally at once, then the answer of Gemini after consent. */
export function QuickContextBubble({
  view,
  task,
  deciding,
  onApprove,
  onDeny,
  onClose,
}: {
  view: QuickContextView;
  /** The task started for this text, followed by the parent. */
  task: TaskRecord | null;
  deciding: boolean;
  onApprove: (approvalId: string) => void;
  onDeny: (approvalId: string) => void;
  onClose: () => void;
}) {
  const { result } = view;
  const approval = task?.pending_approval;
  const answer = task?.status === "completed" ? task.result?.content ?? task.result?.summary : null;
  return (
    <section data-testid="quick-context" aria-label="Szybka akcja kontekstowa" className="space-y-2 text-xs text-fg">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{result ? result.title : view.error ? "Schowek" : "Czytam schowek…"}</p>
          {result?.detail && (
            <p data-testid="quick-context-detail" className="mt-0.5 font-mono text-[11px] break-words text-muted">
              {result.detail}
            </p>
          )}
        </div>
        <button type="button" aria-label="Zamknij werdykt" onClick={onClose} className="shrink-0 rounded-full p-1 text-muted lit-tint/8 hover:text-fg">
          <CloseIcon />
        </button>
      </div>
      {view.error && <p role="alert" className="text-danger-text">{view.error}</p>}
      {result?.note && <p className="text-warn-text">{result.note}</p>}
      {approval ? (
        <div key={approval.id} className="aether-panel-enter space-y-2 border-t border-edge pt-2">
          <p className="text-[11px] text-warn-text">Potrzebna zgoda {approval.risk_level}</p>
          <ConsentRows approval={approval} />
          <div className="flex gap-1.5">
            <button type="button" disabled={deciding} onClick={() => onApprove(approval.id)} className="flex-1 rounded-md bg-tint/12 px-2 py-1 font-medium lit-tint/9 disabled:opacity-40">
              Zatwierdź
            </button>
            <button type="button" disabled={deciding} onClick={() => onDeny(approval.id)} className="flex-1 rounded-md bg-danger/20 px-2 py-1 font-medium text-danger-text lit-danger/12 disabled:opacity-40">
              Odrzuć
            </button>
          </div>
        </div>
      ) : answer ? (
        <p data-testid="quick-context-answer" className="max-h-48 overflow-y-auto border-t border-edge pt-2 leading-relaxed whitespace-pre-wrap select-text">
          {String(answer)}
        </p>
      ) : task?.error ? (
        <p className="text-danger-text">{task.error}</p>
      ) : (
        (view.busy || (task && task.status !== "completed")) && <p role="status" className="text-muted">Analizuję…</p>
      )}
    </section>
  );
}
