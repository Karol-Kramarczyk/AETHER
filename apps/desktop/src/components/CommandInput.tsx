import { useState, type FormEvent, type KeyboardEvent } from "react";
import type { AetherTransport } from "../services/apiClient";
import { useSlashCompletion } from "../services/useSlashCompletion";
import { PaperclipIcon } from "./icons";
import { SlashSuggestions } from "./SlashSuggestions";

interface CommandInputProps {
  onSubmit: (command: string) => Promise<void> | void;
  disabled: boolean;
  submitting: boolean;
  commandHistory: string[];
  errorMessage: string | null;
  noticeMessage?: string | null;
  geminiReady?: boolean;
  geminiModel?: string | null;
  voiceSessionActive?: boolean;
  voiceBusy?: boolean;
  voiceDisabled?: boolean;
  voiceShortcut?: string;
  onToggleVoiceSession?: () => void;
  visionBusy?: boolean;
  visionDisabled?: boolean;
  onAnalyzeScreen?: () => void;
  onAttachFile?: () => void;
  /** Questions go to the local index of the user's files instead of the ordinary chat. */
  searchFiles?: boolean;
  onToggleSearchFiles?: () => void;
  /** Used to complete scene and plugin names in "/" commands. */
  transport?: AetherTransport;
}

export function CommandInput({
  onSubmit,
  disabled,
  submitting,
  commandHistory,
  errorMessage,
  noticeMessage = null,
  geminiReady = false,
  geminiModel = null,
  voiceSessionActive = false,
  voiceBusy = false,
  voiceDisabled = false,
  voiceShortcut = "Ctrl+Shift+Space",
  onToggleVoiceSession,
  visionBusy = false,
  visionDisabled = false,
  onAnalyzeScreen,
  onAttachFile,
  searchFiles = false,
  onToggleSearchFiles,
  transport,
}: CommandInputProps) {
  const [value, setValue] = useState("");
  const [historyIndex, setHistoryIndex] = useState<number>(-1);

  const trimmed = value.trim();
  const canSubmit = !disabled && !submitting && trimmed.length > 0;

  const send = async (nextCommand: string) => {
    setValue("");
    setHistoryIndex(-1);
    await onSubmit(nextCommand);
  };
  const slash = useSlashCompletion(value, setValue, (command) => void send(command), transport);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (canSubmit) {
      await send(trimmed);
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    // Browsing the history must not jump into the list of commands.
    if (historyIndex === -1 && slash.onKeyDown(e)) {
      return;
    }
    if (commandHistory.length === 0) {
      return;
    }
    if (e.key === "ArrowUp") {
      e.preventDefault();
      const nextIdx =
        historyIndex < commandHistory.length - 1 ? historyIndex + 1 : commandHistory.length - 1;
      setHistoryIndex(nextIdx);
      setValue(commandHistory[nextIdx] ?? "");
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (historyIndex <= 0) {
        setHistoryIndex(-1);
        setValue("");
      } else {
        const nextIdx = historyIndex - 1;
        setHistoryIndex(nextIdx);
        setValue(commandHistory[nextIdx] ?? "");
      }
    }
  };

  return (
    <div className="w-full max-w-2xl space-y-2.5">
      <form
        onSubmit={(e) => void handleSubmit(e)}
        className={`aether-tactical-panel aether-chamfer-sm aether-tactical-focus flex items-center gap-2 border bg-[#13151B] p-2 transition focus-within:border-accent-soft ${
          voiceSessionActive
            ? "border-accent-soft/85 shadow-[0_0_24px_-8px_color-mix(in_srgb,_var(--color-accent)_75%,_transparent)]"
            : "border-white/15"
        }`}
      >
        <span
          aria-hidden="true"
          className="pl-2 font-mono text-xs font-bold text-accent-soft select-none"
        >
          &gt;_
        </span>
        <input
          type="text"
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            if (historyIndex !== -1) {
              setHistoryIndex(-1);
            }
          }}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          aria-label="Polecenie dla AETHER"
          placeholder={
            disabled
              ? "Oczekiwanie na połączenie z backendem..."
              : searchFiles
                ? "Zapytaj o swoje pliki i notatki..."
              : geminiReady
                ? `Wpisz polecenie (Gemini: ${geminiModel ?? "gotowy"} · narzędzia lokalnie)...`
                : "Wpisz polecenie (lub dodaj klucz w Settings → AI / Gemini)..."
          }
          className="min-w-0 flex-1 bg-transparent px-2 py-2 text-sm text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
        />
        {onAttachFile && (
          <button
            type="button"
            data-testid="attach-document-btn"
            aria-label="Zapytaj o plik"
            title="Zapytaj o dokument, kod lub obraz — możesz też upuścić plik na okno"
            disabled={visionDisabled}
            onClick={onAttachFile}
            className="shrink-0 p-1.5 text-[#F2F2F5]/65 transition hover:text-white disabled:opacity-45"
          >
            <PaperclipIcon />
          </button>
        )}
        {onAnalyzeScreen && (
          <button
            type="button"
            data-testid="vision-analyze-btn"
            aria-label="Analizuj ekran"
            title="Analizuj ekran na żądanie — lokalnie, bez nagrywania w tle"
            disabled={visionDisabled || visionBusy}
            onClick={onAnalyzeScreen}
            className="aether-cut-sm inline-flex shrink-0 items-center gap-1.5 border border-white/15 bg-[#0A0B0E] px-3 py-2 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/80 transition hover:border-accent-soft/70 hover:text-[#F2F2F5] disabled:cursor-not-allowed disabled:opacity-45"
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 20 20"
              fill="none"
              className="h-3.5 w-3.5"
            >
              <rect
                x="2.5"
                y="3.5"
                width="15"
                height="10.5"
                rx="1"
                stroke="currentColor"
                strokeWidth="1.6"
              />
              <path
                d="M7 17h6M10 14v3"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="square"
              />
            </svg>
            <span>{visionBusy ? "Skan..." : "Analizuj ekran"}</span>
          </button>
        )}
        {onToggleVoiceSession && (
          <button
            type="button"
            data-testid="voice-ptt-btn"
            aria-pressed={voiceSessionActive}
            aria-label={
              voiceSessionActive
                ? `Zakończ sesję głosową (${voiceShortcut})`
                : `Rozpocznij sesję głosową Push-to-Talk (${voiceShortcut})`
            }
            title={
              voiceDisabled
                ? "Tryb głosowy jest wyłączony lub backend niedostępny"
                : voiceSessionActive
                  ? `Zakończ sesję głosową (${voiceShortcut})`
                  : `Push-to-Talk (${voiceShortcut}) — mikrofon domyślnie wyłączony`
            }
            disabled={voiceDisabled || voiceBusy}
            onClick={onToggleVoiceSession}
            className={`aether-cut-sm inline-flex shrink-0 items-center gap-1.5 border px-3 py-2 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] transition disabled:cursor-not-allowed disabled:opacity-45 ${
              voiceSessionActive
                ? "border-accent-soft bg-accent/25 text-accent-pale hover:bg-accent/35"
                : "border-white/15 bg-[#0A0B0E] text-[#F2F2F5]/80 hover:border-accent-soft/70 hover:text-[#F2F2F5]"
            }`}
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 20 20"
              fill="none"
              className="h-3.5 w-3.5"
            >
              <rect
                x="7"
                y="2.5"
                width="6"
                height="9.5"
                rx="3"
                stroke="currentColor"
                strokeWidth="1.6"
              />
              <path
                d="M4.5 9.5a5.5 5.5 0 0 0 11 0M10 15v2.5M7.5 17.5h5"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="square"
              />
            </svg>
            <span>{voiceSessionActive ? "Nasłuch" : "Głos"}</span>
          </button>
        )}
        <button
          type="submit"
          disabled={!canSubmit}
          className="aether-cut-sm shrink-0 bg-accent px-4 py-2 font-mono text-[11px] font-bold uppercase tracking-[0.14em] text-on-accent transition hover:bg-accent-soft disabled:cursor-not-allowed disabled:bg-white/10 disabled:text-[#F2F2F5]/35"
        >
          {submitting ? "Wysyłanie..." : "Wykonaj"}
        </button>
      </form>
      {historyIndex === -1 && (
        <SlashSuggestions suggestions={slash.suggestions} selected={slash.selected} onChoose={slash.choose} />
      )}

      <div
        data-testid="command-gemini-status-bar"
        className="flex flex-wrap items-center justify-between gap-2 rounded-[3px] border border-white/10 bg-[#13151B]/80 px-3 py-1.5 text-[11px] text-[#F2F2F5]/75"
      >
        <span className="inline-flex items-center gap-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-accent-text">
          <span
            className={`h-1.5 w-1.5 rotate-45 ${
              geminiReady ? "bg-[#5AC89A]" : "bg-[#E5A93C]"
            }`}
          />
          {geminiReady
            ? `Gemini API · ${geminiModel ?? "Połączono"}`
            : "Gemini API · Wymagany klucz w Settings"}
        </span>
        {onToggleSearchFiles ? (
          <button
            type="button"
            role="switch"
            aria-checked={searchFiles}
            data-testid="search-files-toggle"
            title="Pytania trafiają do Twoich folderów i notatek; fragmenty wychodzą do Gemini dopiero po zgodzie R2"
            onClick={onToggleSearchFiles}
            className={`rounded-full border px-2.5 py-0.5 transition ${
              searchFiles ? "border-accent-soft bg-accent/25 text-white" : "border-white/15 text-[#F2F2F5]/65 hover:text-white"
            }`}
          >
            Szukaj w moich plikach
          </button>
        ) : (
          <span className="text-[#F2F2F5]/60">
            Wykonywanie narzędzi i kontrola R0–R4 odbywa się lokalnie.
          </span>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[11px] text-[#F2F2F5]/50">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-[#F2F2F5]/45">
            Przykłady:
          </span>
          {[
            "Przygotuj raport projektu",
            "Znajdź i odczytaj plik: README",
            "Pokaż informacje o systemie",
            "Sprawdź status Git",
          ].map((suggestion) => (
            <button
              key={suggestion}
              type="button"
              disabled={disabled || submitting}
              onClick={() => setValue(suggestion)}
              className="rounded-[2px] border border-accent/40 bg-[#13151B] px-2 py-0.5 text-[11px] text-accent-text transition hover:border-accent-soft hover:bg-accent/20 disabled:opacity-40"
            >
              {suggestion}
            </button>
          ))}
        </div>
        {commandHistory.length > 0 && (
          <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/45">
            ↑/↓ historia sesji · Ctrl+K paleta · / komendy
          </span>
        )}
      </div>

      {noticeMessage && !errorMessage && (
        <p role="status" data-testid="command-notice" className="px-1 text-xs break-all text-[#7FDAB3]">
          {noticeMessage}
        </p>
      )}

      {errorMessage && (
        <p
          role="alert"
          className="rounded-[3px] border border-[#E05A6D]/45 bg-[#E05A6D]/12 px-3 py-2 text-xs text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}
    </div>
  );
}
