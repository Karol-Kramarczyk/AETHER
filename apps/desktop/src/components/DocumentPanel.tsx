import { useEffect, useRef, useState, type FormEvent } from "react";
import type { DropIntent } from "../services/documentFile";
import { errorText } from "../services/errors";
import type { DocumentAction, ExtractedDocument } from "../types/system";
import { CopyButton } from "./plugins/ResultView";

type QuickAction = { action: Exclude<DocumentAction, "question">; label: string };

const TEXT_ACTIONS: QuickAction[] = [
  { action: "summarize", label: "Streść" },
  { action: "explain", label: "Wyjaśnij" },
  { action: "key_points", label: "Kluczowe punkty" },
];
const CODE_ACTIONS: QuickAction[] = [
  { action: "explain", label: "Wyjaśnij" },
  { action: "find_bugs", label: "Znajdź błędy" },
  { action: "simplify", label: "Przerób / uprość" },
  { action: "summarize", label: "Streść" },
];
const IMAGE_ACTIONS: QuickAction[] = [
  { action: "summarize", label: "Opisz obraz" },
  { action: "explain", label: "Wyjaśnij" },
];

const ACTION_CLASS =
  "rounded-md bg-tint/10 px-2.5 py-1.5 text-[11px] font-medium transition hover:bg-tint/18 disabled:opacity-40 disabled:hover:bg-tint/10";

export interface DocumentPanelProps {
  filename: string;
  document: ExtractedDocument | null;
  busy: "reading" | "asking" | null;
  answer: string | null;
  errorMessage: string | null;
  geminiReady: boolean;
  onAsk: (action: DocumentAction, question?: string) => void;
  onSpeak?: (text: string) => void;
  /** Local text recognition of a dropped picture; nothing is sent. */
  onReadImage?: () => Promise<string>;
  onDismiss: () => void;
  /** What the user chose when dropping the file. Sending it still needs the consent below. */
  intent?: DropIntent | null;
}

/** Mount with key={document_id} so that consent never carries over to another file. */
export function DocumentPanel({
  filename,
  document,
  busy,
  answer,
  errorMessage,
  geminiReady,
  onAsk,
  onSpeak,
  onReadImage,
  onDismiss,
  intent = null,
}: DocumentPanelProps) {
  const [consent, setConsent] = useState(false);
  const [question, setQuestion] = useState("");
  const [reading, setReading] = useState(false);
  const [localText, setLocalText] = useState<string | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const locked = !consent || !geminiReady || busy !== null;
  const image = document?.kind === "image";
  const actions = image ? IMAGE_ACTIONS : document?.kind === "code" ? CODE_ACTIONS : TEXT_ACTIONS;

  const readLocally = async () => {
    setReading(true);
    setLocalError(null);
    try {
      setLocalText(await onReadImage!());
    } catch (err) {
      setLocalError(errorText(err, "Nie udało się odczytać tekstu z obrazu."));
    } finally {
      setReading(false);
    }
  };

  // Reading text from a picture stays on this computer, so it can start at once.
  const startedRef = useRef(false);
  const questionRef = useRef<HTMLInputElement | null>(null);
  useEffect(() => {
    if (!document || startedRef.current) {
      return;
    }
    startedRef.current = true;
    if (intent === "ocr" && image && onReadImage) {
      void readLocally();
    } else if (intent === "question") {
      questionRef.current?.focus();
    }
  });

  const handleQuestion = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = question.trim();
    if (!locked && trimmed) {
      onAsk("question", trimmed);
    }
  };

  return (
    <section
      aria-label="Dokument"
      data-testid="document-panel"
      className="w-full space-y-2.5 rounded-xl border border-edge bg-surface p-3 text-xs text-fg"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-medium" title={filename}>
            {filename}
          </p>
          {document && (
            <p className="text-[11px] text-muted">
              {image
                ? `Obraz ${document.width} × ${document.height} px · tylko w pamięci`
                : `${document.char_count.toLocaleString("pl-PL")} znaków`}
              {document.truncated && " · wczytano tylko początek pliku"}
              {document.secrets_masked && " · zamaskowano sekrety"}
            </p>
          )}
        </div>
        <button
          type="button"
          aria-label="Zamknij dokument"
          data-testid="document-dismiss-btn"
          onClick={onDismiss}
          className="px-1 text-muted hover:text-fg"
        >
          ✕
        </button>
      </div>

      {busy === "reading" && <p role="status">Odczytuję plik na tym komputerze…</p>}

      {document && (
        <>
          {image ? (
            onReadImage && (
              <>
                <button
                  type="button"
                  data-testid="document-ocr-btn"
                  disabled={reading}
                  onClick={() => void readLocally()}
                  className={ACTION_CLASS}
                >
                  {reading ? "Czytam…" : "Odczytaj tekst lokalnie"}
                </button>
                {localText && (
                  <>
                    <pre
                      data-testid="document-ocr-text"
                      className="max-h-40 overflow-auto rounded-md bg-canvas/30 p-2 font-mono text-[11px] whitespace-pre-wrap select-text"
                    >
                      {localText}
                    </pre>
                    <CopyButton key={localText} text={localText} />
                  </>
                )}
                {localError && (
                  <p role="alert" className="text-warn-text">
                    {localError}
                  </p>
                )}
              </>
            )
          ) : (
            <p
              data-testid="document-preview"
              className="line-clamp-2 break-words text-[11px] text-muted"
            >
              {document.preview}
            </p>
          )}
          <label className="flex cursor-pointer items-start gap-2 text-[11px] leading-snug text-warn-text">
            <input
              type="checkbox"
              data-testid="document-consent"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
              className="mt-0.5 accent-accent"
            />
            Zgadzam się wysłać {image ? "ten obraz" : "tekst tego pliku"} do Google Gemini (R2). Bez zgody
            nic nie opuszcza komputera.
          </label>
          {!geminiReady && (
            <p className="text-[11px] text-muted">
              Najpierw dodaj klucz w Ustawienia → AI / Gemini.
            </p>
          )}
          <div className="flex flex-wrap gap-1.5">
            {actions.map(({ action, label }) => (
              <button
                key={action}
                type="button"
                data-testid={`document-action-${action}`}
                disabled={locked}
                onClick={() => onAsk(action)}
                className={`${ACTION_CLASS} ${action === intent ? "outline-1 outline-accent" : ""}`}
              >
                {label}
              </button>
            ))}
          </div>
          <form onSubmit={handleQuestion} className="flex gap-1.5">
            <input
              ref={questionRef}
              type="text"
              aria-label="Pytanie o dokument"
              data-testid="document-question-input"
              value={question}
              maxLength={1000}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Własne pytanie o plik…"
              className="min-w-0 flex-1 rounded-md border border-edge bg-canvas/30 px-2 py-1.5 placeholder:text-muted focus:border-accent focus:outline-none"
            />
            <button type="submit" disabled={locked || !question.trim()} className={ACTION_CLASS}>
              Zapytaj
            </button>
          </form>
        </>
      )}

      {busy === "asking" && <p role="status">Gemini czyta dokument…</p>}
      {errorMessage && (
        <p role="alert" className="rounded-md bg-danger/12 px-2.5 py-1.5 text-danger-text">
          {errorMessage}
        </p>
      )}
      {answer && (
        <div className="rounded-md bg-tint/5 px-2.5 py-2">
          <p
            data-testid="document-answer"
            className="max-h-56 overflow-y-auto leading-relaxed whitespace-pre-wrap select-text"
          >
            {answer}
          </p>
          {onSpeak && (
            <button
              type="button"
              onClick={() => onSpeak(answer)}
              className="mt-1.5 text-[11px] text-accent-text hover:text-fg"
            >
              Przeczytaj na głos
            </button>
          )}
        </div>
      )}
    </section>
  );
}
