import { useCallback, useEffect, useState, type MouseEvent } from "react";
import { ApiClientError } from "../../services/apiClient";
import type { ClipboardMonitorResponse } from "../../types/system";
import { HAND_CLICK_DETAIL } from "../handPointer";
import type { ArWindowProps } from "../registry";
import { AR_BUTTON, AR_PRIMARY_BUTTON } from "./shared";

const REFRESH_MS = 2500;

function Body({ text }: { text: string }) {
  return (
    <p className="min-h-0 flex-1 overflow-auto rounded-xl bg-black/30 p-3.5 leading-relaxed break-words whitespace-pre-wrap">
      {text}
    </p>
  );
}

function DocumentCard({ context }: Pick<ArWindowProps, "context">) {
  const [needsMouse, setNeedsMouse] = useState(false);
  const file = context.document;
  if (!file) {
    return null;
  }
  // Sending a document to Gemini is an R2 consent, and no gesture may grant one.
  const summarize = (e: MouseEvent) => {
    if (e.detail === HAND_CLICK_DETAIL) {
      setNeedsMouse(true);
      return;
    }
    setNeedsMouse(false);
    context.onSummarizeDocument();
  };
  return (
    <>
      <p className="truncate font-medium" title={file.filename}>
        {file.filename}
      </p>
      <Body text={file.answer ?? file.preview ?? (file.busy ? "Odczytuję plik…" : "Brak podglądu.")} />
      {file.error && (
        <p role="alert" className="text-[#F4A6B0]">
          {file.error}
        </p>
      )}
      <p role={needsMouse ? "alert" : undefined} className={needsMouse ? "text-[#F2C97D]" : "text-xs text-white/55"}>
        {needsMouse
          ? "To zgoda R2: kliknij „Streść” myszą."
          : "„Streść” wysyła tekst z zamaskowanymi sekretami do Gemini (zgoda R2, tylko mysz)."}
      </p>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={file.busy || !file.preview || !context.geminiReady}
          onClick={summarize}
          className={`${AR_PRIMARY_BUTTON} flex-1`}
        >
          {file.busy ? "Pracuję…" : "Streść"}
        </button>
        <button type="button" onClick={context.onCloseDocument} className={`${AR_BUTTON} flex-1`}>
          Wyczyść
        </button>
      </div>
    </>
  );
}

function ClipboardCard({ context }: Pick<ArWindowProps, "context">) {
  const { transport } = context;
  const [clip, setClip] = useState<ClipboardMonitorResponse | null>(null);
  const [clearedHash, setClearedHash] = useState<string | null>(null);
  const [started, setStarted] = useState<{ hash: string; taskId: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const next = (await transport.monitorClipboard?.()) ?? null;
      setClip(next);
      return next;
    } catch {
      return null;
    }
  }, [transport]);

  useEffect(() => {
    void refresh();
    const id = window.setInterval(() => void refresh(), REFRESH_MS);
    return () => window.clearInterval(id);
  }, [refresh]);

  const hash = clip?.has_text ? clip.sequence_hash : null;
  const visible = hash !== null && hash !== clearedHash;
  const task =
    started?.hash === hash && context.currentTask?.id === started?.taskId ? context.currentTask : null;
  const result = typeof task?.result?.content === "string" ? task.result.content : null;

  const shorten = async () => {
    if (!hash || !transport.startClipboardAction) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      // Never send anything other than what the preview shows.
      if ((await refresh())?.sequence_hash !== hash) {
        setError("Schowek się zmienił. Sprawdź podgląd i spróbuj ponownie.");
        return;
      }
      const next = await transport.startClipboardAction("shorten");
      setStarted({ hash, taskId: next.id });
      context.onTaskStarted(next);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Nie udało się streścić schowka.");
    } finally {
      setBusy(false);
    }
  };

  if (clip && !clip.enabled) {
    return (
      <p className="leading-relaxed text-white/70">
        Podgląd schowka jest wyłączony. Włącz „Clipboard Quick Actions” w Settings → Ogólne i Orb
        albo wczytaj dokument, przeciągając plik na okno AETHER.
      </p>
    );
  }
  return (
    <>
      <p className="font-medium">
        Schowek{visible && <span className="text-white/50"> · {clip?.char_count} znaków</span>}
      </p>
      <Body
        text={
          !visible
            ? "Skopiuj tekst albo przeciągnij plik na okno AETHER."
            : (result ?? clip?.preview ?? "")
        }
      />
      {(error ?? task?.error) && (
        <p role="alert" className="text-[#F4A6B0]">
          {error ?? task?.error}
        </p>
      )}
      <p
        role={task?.pending_approval ? "alert" : undefined}
        className={task?.pending_approval ? "text-[#F2C97D]" : "text-xs text-white/55"}
      >
        {task?.pending_approval
          ? "Czeka na zgodę R2. Otwórz Assistant i zdecyduj myszą."
          : "„Streść” zapyta o zgodę R2, a potem wyśle tekst z zamaskowanymi sekretami do Gemini."}
      </p>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={!visible || busy || context.busy || !context.geminiReady}
          onClick={() => void shorten()}
          className={`${AR_PRIMARY_BUTTON} flex-1`}
        >
          {busy ? "Pracuję…" : "Streść"}
        </button>
        <button
          type="button"
          disabled={!visible}
          onClick={() => {
            setClearedHash(hash);
            setStarted(null);
            setError(null);
          }}
          className={`${AR_BUTTON} flex-1`}
        >
          Wyczyść
        </button>
      </div>
    </>
  );
}

export function CardWindow({ context }: ArWindowProps) {
  return (
    <div className="flex h-full flex-col gap-3 text-[13px]">
      {context.document ? (
        <DocumentCard key={context.document.filename} context={context} />
      ) : (
        <ClipboardCard context={context} />
      )}
    </div>
  );
}
