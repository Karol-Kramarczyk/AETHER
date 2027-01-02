import { useEffect, useRef } from "react";
import { CLIPBOARD_AI_ACTIONS } from "../services/clipboardActions";
import type { ClipboardActionType, QuickContextResult, TaskRecord } from "../types/system";
import { ConsentRows } from "./ConsentRows";
import { CloseIcon } from "./icons";
import { CopyButton } from "./plugins/ResultView";

export type QuickContextAction = ClipboardActionType | "note";

export interface QuickContextView {
  busy: boolean;
  result: QuickContextResult | null;
  error: string | null;
  /** What the user chose; `null` while the menu is shown. */
  action?: QuickContextAction | null;
  /** Confirmation of a saved note. */
  saved?: string | null;
}

const ACTIONS: ReadonlyArray<{ id: QuickContextAction; label: string; hint: string }> = [
  ...CLIPBOARD_AI_ACTIONS.map((item) => ({ ...item, hint: "zgoda R2" })),
  { id: "note", label: "Zapisz do /note", hint: "lokalnie, bez AI" },
];
const BUTTON = "rounded-md bg-tint/8 px-2.5 py-1 font-medium lit-tint/9 disabled:opacity-40";

/** Five actions on the text in the clipboard, by the Orb: the menu, then the question about consent, then the answer. */
export function QuickContextBubble({
  view,
  task,
  deciding,
  onAction,
  onApprove,
  onDeny,
  onBack,
  onOpen,
  onClose,
}: {
  view: QuickContextView;
  /** The task started for this text, followed by the parent. */
  task: TaskRecord | null;
  deciding: boolean;
  onAction: (action: QuickContextAction) => void;
  onApprove: (approvalId: string) => void;
  onDeny: (approvalId: string) => void;
  /** Reads the clipboard again and shows the menu. */
  onBack: () => void;
  /** Shows the answer or the note in the main window. */
  onOpen: () => void;
  onClose: () => void;
}) {
  const { result, action = null, saved = null } = view;
  const menuRef = useRef<HTMLDivElement | null>(null);
  const menuOpen = result !== null && action === null;
  useEffect(() => {
    if (menuOpen) {
      menuRef.current?.querySelector<HTMLButtonElement>("button:enabled")?.focus();
    }
  }, [menuOpen]);

  const chosen = ACTIONS.find((item) => item.id === action);
  const approval = task?.pending_approval;
  const finished = task?.status === "completed" ? task.result?.content ?? task.result?.summary : null;
  const answer = saved ?? (finished ? String(finished) : null);
  const failure =
    view.error ??
    task?.error ??
    (task?.status === "cancelled" ? "Anulowano. Tekst nie został wysłany." : task?.status === "failed" ? "Nie udało się wykonać tej akcji." : null);

  return (
    <section data-testid="quick-context" aria-label="Szybkie akcje schowka" className="space-y-2 text-xs text-fg">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{chosen?.label ?? result?.title ?? (view.error ? "Schowek" : "Czytam schowek…")}</p>
          {menuOpen && (
            <>
              <p data-testid="quick-context-detail" className="mt-0.5 font-mono text-[11px] break-words text-muted">
                {result.detail}
              </p>
              <p data-testid="quick-context-preview" className="mt-1 line-clamp-2 text-[11px] break-words text-fg/75">
                {result.preview}
              </p>
            </>
          )}
        </div>
        <button type="button" aria-label="Zamknij akcje schowka" onClick={onClose} className="shrink-0 rounded-full p-1 text-muted lit-tint/8 hover:text-fg">
          <CloseIcon />
        </button>
      </div>

      {menuOpen && (
        <div ref={menuRef} role="group" aria-label="Akcje na schowku" className="space-y-1">
          {ACTIONS.map((item) => (
            <button
              key={item.id}
              type="button"
              data-testid={`quick-context-${item.id}`}
              disabled={view.busy || (item.id !== "note" && !result.ai_ready)}
              onClick={() => onAction(item.id)}
              className="flex w-full items-baseline justify-between gap-3 rounded-md bg-tint/6 px-2.5 py-1.5 text-left lit-tint/9 disabled:opacity-40"
            >
              <span className="font-medium">{item.label}</span>
              <span className="shrink-0 text-[10px] text-muted">{item.hint}</span>
            </button>
          ))}
          <p className="pt-0.5 text-[10px] text-muted">
            {result.ai_ready
              ? "Do Gemini tekst trafia dopiero po Twojej zgodzie, z ukrytymi kluczami i hasłami."
              : "Akcje AI wymagają klucza Google Gemini: Ustawienia → AI / Gemini."}
          </p>
        </div>
      )}

      {!menuOpen &&
        (failure ? (
          <p role="alert" className="break-words text-danger-text">{failure}</p>
        ) : approval ? (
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
          <p data-testid="quick-context-answer" className="max-h-48 overflow-y-auto border-t border-edge pt-2 leading-relaxed break-words whitespace-pre-wrap select-text">
            {answer}
          </p>
        ) : (
          <p role="status" className="text-muted">{action ? "Pracuję…" : "Czytam schowek…"}</p>
        ))}

      {!menuOpen && (failure || answer) && !approval && (
        <div className="flex flex-wrap items-center gap-1.5">
          {answer && !failure && (
            <>
              {action !== "note" && <CopyButton text={answer} />}
              <button type="button" data-testid="quick-context-open" onClick={onOpen} className={BUTTON}>
                Otwórz
              </button>
            </>
          )}
          <button type="button" data-testid="quick-context-back" onClick={onBack} className={`${BUTTON} ml-auto text-muted hover:text-fg`}>
            {action ? "Inne akcje" : "Spróbuj ponownie"}
          </button>
        </div>
      )}
    </section>
  );
}
