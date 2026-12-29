import { useCallback, useEffect, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import type { VoiceNote } from "../types/system";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "./settings/ui";

const POLL_MS = 400;
/** Phrases understood by the ordinary command for reminders. */
const WHEN = [
  { value: "za 10 min", label: "za 10 minut" },
  { value: "za 1 godz", label: "za godzinę" },
  { value: "jutro o 9:00", label: "jutro o 9:00" },
];

/** Follows a recording started by "/voice-note". Esc or Stop ends it; the text stays on this computer. */
export function VoiceNotePanel({
  transport,
  onSubmitCommand,
  onSendToChat,
  onRecording,
  onClose,
}: {
  transport: AetherTransport;
  onSubmitCommand: (command: string) => void;
  onSendToChat: (text: string) => void;
  /** Keeps the Orb open while the microphone is on. */
  onRecording: (recording: boolean) => void;
  onClose: () => void;
}) {
  const [note, setNote] = useState<VoiceNote | null>(null);
  const [text, setText] = useState("");
  const [when, setWhen] = useState(WHEN[0].value);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const state = note?.state;

  const show = useCallback((next: VoiceNote) => {
    setNote(next);
    if (next.state === "ready") {
      setText(next.text);
    }
  }, []);
  const fail = useCallback((err: unknown) => {
    setNote(null);
    setError(errorText(err, "Nie udało się nagrać notatki."));
  }, []);

  const start = useCallback(() => {
    setError(null);
    setMessage(null);
    transport.startVoiceNote!().then(show, fail);
  }, [fail, show, transport]);
  useEffect(() => void transport.getVoiceNote!().then(show, fail), [fail, show, transport]);

  useEffect(() => {
    if (state !== "recording" && state !== "transcribing") {
      return;
    }
    const timer = window.setInterval(() => void transport.getVoiceNote!().then(show, fail), POLL_MS);
    return () => window.clearInterval(timer);
  }, [fail, show, state, transport]);

  const stop = useCallback(() => void transport.stopVoiceNote!().then(show, fail), [fail, show, transport]);
  const recording = state === "recording";
  useEffect(() => {
    onRecording(recording);
    return () => onRecording(false);
  }, [onRecording, recording]);
  useEffect(() => {
    if (!recording) {
      return;
    }
    // Before every other Esc handler: the first press only ends the recording.
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopImmediatePropagation();
        stop();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [recording, stop]);

  const close = () => {
    void transport.discardVoiceNote?.().catch(() => undefined);
    onClose();
  };
  const save = async () => {
    setError(null);
    try {
      const saved = await transport.runPluginTool!("notes-quickpad", "save", { content: text.trim(), tags: "głos" });
      setMessage("result" in saved ? String(saved.result.summary ?? "Zapisano notatkę.") : "Zapisano notatkę.");
    } catch (err) {
      setError(errorText(err, "Nie udało się zapisać. Włącz wtyczkę Notatki w Settings → Wtyczki."));
    }
  };
  const clean = text.trim().replace(/\s+/g, " ");

  return (
    <section
      aria-label="Notatka głosowa"
      data-testid="voice-note-panel"
      className="w-full space-y-3 rounded-xl border border-white/10 bg-[#111217] p-3 text-xs"
    >
      {recording && (
        <div className="flex items-center gap-3">
          <span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-[#E05A6D] motion-safe:animate-pulse" />
          <span role="status" className="mr-auto tabular-nums">
            Nagrywam {Math.floor(note!.seconds)} / {Math.round(note!.max_seconds)} s
          </span>
          <button type="button" onClick={stop} className={PRIMARY_BUTTON}>
            Stop (Esc)
          </button>
        </div>
      )}
      {state === "transcribing" && <p role="status">Zamieniam mowę na tekst na tym komputerze…</p>}
      {state === "ready" && (
        <>
          <textarea
            aria-label="Treść notatki głosowej"
            rows={4}
            value={text}
            onChange={(e) => setText(e.target.value)}
            className={`${FIELD} w-full`}
          />
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" disabled={!clean} onClick={() => void save()} className={PRIMARY_BUTTON}>
              Zapisz w notatkach
            </button>
            <button type="button" disabled={!clean} onClick={() => { onSendToChat(text.trim()); close(); }} className={SECONDARY_BUTTON}>
              Wyślij do czatu
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={!clean}
              onClick={() => {
                onSubmitCommand(`przypomnij mi ${when}: ${clean}`);
                close();
              }}
              className={SECONDARY_BUTTON}
            >
              Utwórz przypomnienie
            </button>
            <select aria-label="Termin przypomnienia" value={when} onChange={(e) => setWhen(e.target.value)} className={FIELD}>
              {WHEN.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
        </>
      )}
      {(error ?? (state === "error" ? note!.error : null)) && (
        <p role="alert" className="text-[#F4A6B0]">
          {error ?? note!.error}
        </p>
      )}
      {message && (
        <p role="status" className="text-[#7FDAB3]">
          {message}
        </p>
      )}
      {!recording && state !== "transcribing" && (note || error) && (
        <div className="flex gap-3 text-[#F2F2F5]/60">
          <button type="button" onClick={start} className="hover:text-white">
            Nagraj ponownie
          </button>
          <button type="button" onClick={close} className="hover:text-white">
            Zamknij
          </button>
        </div>
      )}
    </section>
  );
}
