import { useState, type FormEvent } from "react";
import type { DocumentAction, ExtractedDocument } from "../types/system";

const ACTIONS: Array<{ action: Exclude<DocumentAction, "question">; label: string }> = [
  { action: "summarize", label: "Streść" },
  { action: "explain", label: "Wyjaśnij" },
  { action: "key_points", label: "Kluczowe punkty" },
];

const ACTION_CLASS =
  "rounded-md bg-white/10 px-2.5 py-1.5 text-[11px] font-medium transition hover:bg-white/18 disabled:opacity-40 disabled:hover:bg-white/10";

export interface DocumentPanelProps {
  filename: string;
  document: ExtractedDocument | null;
  busy: "reading" | "asking" | null;
  answer: string | null;
  errorMessage: string | null;
  geminiReady: boolean;
  onAsk: (action: DocumentAction, question?: string) => void;
  onSpeak?: (text: string) => void;
  onDismiss: () => void;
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
  onDismiss,
}: DocumentPanelProps) {
  const [consent, setConsent] = useState(false);
  const [question, setQuestion] = useState("");
  const locked = !consent || !geminiReady || busy !== null;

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
      className="w-full space-y-2.5 rounded-xl border border-white/10 bg-[#111217] p-3 text-xs text-[#F2F2F5]"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-medium" title={filename}>
            {filename}
          </p>
          {document && (
            <p className="text-[11px] text-[#F2F2F5]/55">
              {document.char_count.toLocaleString("pl-PL")} znaków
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
          className="px-1 text-[#F2F2F5]/60 hover:text-white"
        >
          ✕
        </button>
      </div>

      {busy === "reading" && <p role="status">Odczytuję plik na tym komputerze…</p>}

      {document && (
        <>
          <p
            data-testid="document-preview"
            className="line-clamp-2 break-words text-[11px] text-[#F2F2F5]/55"
          >
            {document.preview}
          </p>
          <label className="flex cursor-pointer items-start gap-2 text-[11px] leading-snug text-[#F2C97D]">
            <input
              type="checkbox"
              data-testid="document-consent"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
              className="mt-0.5 accent-[#7B3FE4]"
            />
            Zgadzam się wysłać tekst tego pliku do Google Gemini (R2). Bez zgody nic nie opuszcza
            komputera.
          </label>
          {!geminiReady && (
            <p className="text-[11px] text-[#F2F2F5]/60">
              Najpierw dodaj klucz w Ustawienia → AI / Gemini.
            </p>
          )}
          <div className="flex flex-wrap gap-1.5">
            {ACTIONS.map(({ action, label }) => (
              <button
                key={action}
                type="button"
                data-testid={`document-action-${action}`}
                disabled={locked}
                onClick={() => onAsk(action)}
                className={ACTION_CLASS}
              >
                {label}
              </button>
            ))}
          </div>
          <form onSubmit={handleQuestion} className="flex gap-1.5">
            <input
              type="text"
              aria-label="Pytanie o dokument"
              data-testid="document-question-input"
              value={question}
              maxLength={1000}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Własne pytanie o plik…"
              className="min-w-0 flex-1 rounded-md border border-white/12 bg-black/30 px-2 py-1.5 placeholder:text-[#F2F2F5]/40 focus:border-[#7B3FE4] focus:outline-none"
            />
            <button type="submit" disabled={locked || !question.trim()} className={ACTION_CLASS}>
              Zapytaj
            </button>
          </form>
        </>
      )}

      {busy === "asking" && <p role="status">Gemini czyta dokument…</p>}
      {errorMessage && (
        <p role="alert" className="rounded-md bg-[#E05A6D]/12 px-2.5 py-1.5 text-[#F4A6B0]">
          {errorMessage}
        </p>
      )}
      {answer && (
        <div className="rounded-md bg-white/5 px-2.5 py-2">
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
              className="mt-1.5 text-[11px] text-[#C5B4FA] hover:text-white"
            >
              Przeczytaj na głos
            </button>
          )}
        </div>
      )}
    </section>
  );
}
