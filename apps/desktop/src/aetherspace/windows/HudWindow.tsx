import { useState, type FormEvent } from "react";
import type { ArWindowProps } from "../registry";
import { AR_BUTTON, AR_FIELD, AR_PRIMARY_BUTTON } from "./shared";

export function HudWindow({ context }: ArWindowProps) {
  const [command, setCommand] = useState("");
  const blocked = context.busy || !context.backendOnline;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = command.trim();
    if (trimmed && !blocked) {
      context.onSubmitCommand(trimmed);
      setCommand("");
    }
  };

  return (
    <div className="flex h-full flex-col gap-3 text-[13px]">
      <p data-testid="ar-hud-status" className="flex items-center gap-2 text-white/75">
        <span
          aria-hidden="true"
          className={`h-2 w-2 shrink-0 rounded-full ${
            context.backendOnline ? "bg-[#7B3FE4]" : "bg-[#E05A6D]"
          }`}
        />
        {context.statusLabel}
      </p>

      {context.awaitingApproval && (
        <p role="status" className="rounded-xl bg-[#E5A93C]/15 px-3.5 py-2.5 text-[#F2C97D]">
          Zadanie czeka na zgodę. Otwórz Assistant i zdecyduj myszą — gest nie może zatwierdzać.
        </p>
      )}
      {context.errorMessage && (
        <p role="alert" className="rounded-xl bg-[#E05A6D]/15 px-3.5 py-2.5 text-[#F4A6B0]">
          {context.errorMessage}
        </p>
      )}

      <div
        data-testid="ar-hud-reply"
        className="min-h-0 flex-1 overflow-auto text-[15px] leading-relaxed whitespace-pre-wrap"
      >
        {context.lastReply ?? (
          <span className="text-white/50">Tu pojawi się ostatnia odpowiedź.</span>
        )}
      </div>

      <button
        type="button"
        disabled={context.voiceDisabled}
        aria-pressed={context.listening}
        onClick={context.onToggleListening}
        className={context.listening ? AR_PRIMARY_BUTTON : AR_BUTTON}
      >
        {context.listening ? "Zakończ nasłuch" : "Mów do AETHER"}
      </button>
      <form onSubmit={submit} className="flex gap-2">
        <input
          aria-label="Polecenie dla AETHER"
          value={command}
          onChange={(e) => setCommand(e.target.value)}
          placeholder="Napisz polecenie"
          className={AR_FIELD}
        />
        <button type="submit" disabled={blocked || !command.trim()} className={AR_BUTTON}>
          Wyślij
        </button>
      </form>
    </div>
  );
}
