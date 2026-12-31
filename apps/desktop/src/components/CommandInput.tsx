import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode, type RefObject } from "react";
import type { MicrophoneState } from "../types/system";
import type { AetherTransport } from "../services/apiClient";
import { useDraft, type Draft } from "../services/draft";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
import { isClearCommand, isMuteCommand } from "../services/slashCommands";
import { usePromptHistory } from "../services/usePromptHistory";
import { useSlashCompletion } from "../services/useSlashCompletion";
import {
  ClipboardIcon,
  DockIcon,
  MicIcon,
  PaperclipIcon,
  PlusIcon,
  ScanTextIcon,
  SendIcon,
  StopIcon,
  WaveIcon,
} from "./icons";
import { MicMutedMark, MicrophoneButton } from "./MicrophoneButton";
import { SlashSuggestions } from "./SlashSuggestions";

interface CommandInputProps {
  onSubmit: (command: string) => Promise<void> | void;
  /** Ctrl+Shift+Enter, or with Alt when `interactive`. */
  onSubmitLive?: (command: string, interactive: boolean) => void;
  disabled: boolean;
  submitting: boolean;
  /** Only `/clear` can be sent, even when `disabled`. */
  clearOnly?: boolean;
  /** Given while a reply is being written; replaces the send button. */
  onStop?: () => void;
  /** No answer yet; the button breathes calmly. */
  waiting?: boolean;
  /** Text kept by the parent, so that it survives a change of the view. */
  draft?: Draft;
  inputRef?: RefObject<HTMLInputElement | null>;
  commandHistory: string[];
  errorMessage: string | null;
  noticeMessage?: string | null;
  geminiReady?: boolean;
  geminiModel?: string | null;
  onOpenAISettings?: () => void;
  voiceSessionActive?: boolean;
  voiceBusy?: boolean;
  voiceDisabled?: boolean;
  voiceShortcut?: string;
  onToggleVoiceSession?: () => void;
  /** Mute state shared with Windows; without it the switch is not shown. */
  microphone?: MicrophoneState | null;
  microphoneShortcut?: string;
  onToggleMicrophone?: () => void;
  visionBusy?: boolean;
  visionDisabled?: boolean;
  onAnalyzeScreen?: () => void;
  onReadScreenText?: () => void;
  onVoiceNote?: () => void;
  onAttachFile?: () => void;
  /** `/ask-docs` is available. */
  canAskDocs?: boolean;
  /** Questions go to the local index of the user's files instead of the ordinary chat. */
  searchFiles?: boolean;
  onToggleSearchFiles?: () => void;
  /** Suggestions above the empty composer. */
  showStarters?: boolean;
  /** Used to complete scene and plugin names in "/" commands. */
  transport?: AetherTransport;
}

const STARTERS = [
  "Pokaż informacje o systemie",
  "Sprawdź status Git",
  "Przygotuj raport projektu",
  "Znajdź i odczytaj plik: README",
];
const ROUND = "flex h-9 w-9 shrink-0 items-center justify-center rounded-full disabled:opacity-40";

export function CommandInput({
  onSubmit,
  onSubmitLive,
  disabled,
  submitting,
  clearOnly = false,
  onStop,
  waiting = false,
  draft,
  inputRef: givenRef,
  commandHistory,
  errorMessage,
  noticeMessage = null,
  geminiReady = false,
  geminiModel = null,
  onOpenAISettings,
  voiceSessionActive = false,
  voiceBusy = false,
  voiceDisabled = false,
  voiceShortcut = "Ctrl+Shift+Space",
  onToggleVoiceSession,
  microphone = null,
  microphoneShortcut,
  onToggleMicrophone,
  visionBusy = false,
  visionDisabled = false,
  onAnalyzeScreen,
  onReadScreenText,
  onVoiceNote,
  onAttachFile,
  canAskDocs = false,
  searchFiles = false,
  onToggleSearchFiles,
  showStarters = false,
  transport,
}: CommandInputProps) {
  const [value, setValue] = useDraft(draft);
  const past = usePromptHistory(setValue, commandHistory);
  const [menuOpen, setMenuOpen] = useState(false);
  const ownRef = useRef<HTMLInputElement | null>(null);
  const inputRef = givenRef ?? ownRef;
  const menuRef = useRef<HTMLDivElement | null>(null);

  const trimmed = value.trim();
  const canSend = (text: string) => isMuteCommand(text) || (clearOnly ? isClearCommand(text) : !disabled && !submitting && text.length > 0);
  const canSubmit = canSend(trimmed);

  const send = async (nextCommand: string) => {
    if (!canSend(nextCommand)) {
      return;
    }
    setValue("");
    past.reset();
    await onSubmit(nextCommand);
  };
  const slash = useSlashCompletion(value, setValue, (command) => void send(command), transport);

  useEscapeLayer(menuOpen, ESC.menu, () => setMenuOpen(false));
  useEffect(() => {
    if (!menuOpen) {
      return;
    }
    const onPointerDown = (e: PointerEvent) => {
      if (!menuRef.current?.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    window.addEventListener("pointerdown", onPointerDown);
    return () => window.removeEventListener("pointerdown", onPointerDown);
  }, [menuOpen]);

  const fill = (text: string) => {
    setValue(text);
    past.reset();
    inputRef.current?.focus();
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (canSubmit) {
      await send(trimmed);
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (onSubmitLive && e.key === "Enter" && e.ctrlKey && e.shiftKey) {
      e.preventDefault();
      if (!disabled && !submitting) {
        setValue("");
        past.reset();
        onSubmitLive(trimmed, e.altKey);
      }
      return;
    }
    // Browsing the history must not jump into the list of commands.
    if (past.browsing || !slash.onKeyDown(e)) {
      past.onKeyDown(e);
    }
  };

  const menuItem = (label: string, icon: ReactNode, run: (() => void) | undefined, options: { hint?: string; testId?: string; disabled?: boolean } = {}) =>
    run && (
      <button
        type="button"
        role="menuitem"
        data-testid={options.testId}
        disabled={options.disabled}
        onClick={() => {
          setMenuOpen(false);
          run();
        }}
        className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left lit-tint/8 disabled:opacity-40"
      >
        <span className="text-muted">{icon}</span>
        <span className="flex-1">{label}</span>
        {options.hint && <span className="font-mono text-[11px] text-muted">{options.hint}</span>}
      </button>
    );

  return (
    <div className="@container w-full space-y-2.5">
      {showStarters && !value && (
        <div data-testid="starter-chips" className="flex justify-center gap-2 pb-1">
          {STARTERS.map((suggestion, index) => (
            <button
              key={suggestion}
              type="button"
              disabled={disabled || submitting}
              onClick={() => fill(suggestion)}
              className={`rounded-full border border-edge bg-tint/4 px-3 py-1.5 text-[11px] whitespace-nowrap text-fg/75 lit-tint/4 lit-ring-edge-strong hover:text-fg disabled:opacity-40 ${
                ["", "", "hidden @md:block", "hidden @min-[600px]:block"][index]
              }`}
            >
              {suggestion.replace(": README", "")}
            </button>
          ))}
        </div>
      )}

      {noticeMessage && !errorMessage && (
        <p role="status" data-testid="command-notice" className="px-3 text-xs break-all text-ok-text">
          {noticeMessage}
        </p>
      )}
      {errorMessage && (
        <p role="alert" className="rounded-lg bg-danger/12 px-3.5 py-2 text-xs text-danger-text">
          {errorMessage}
        </p>
      )}
      {!past.browsing && (
        <SlashSuggestions suggestions={slash.suggestions} selected={slash.selected} onChoose={slash.choose} />
      )}

      <form
        onSubmit={(e) => void handleSubmit(e)}
        data-testid="glass-composer"
        className={`aether-float relative flex items-center gap-1 rounded-full p-1.5 focus-within:border-accent/60 ${
          voiceSessionActive ? "border-accent/60" : ""
        }`}
      >
        <div ref={menuRef} className="shrink-0">
          <button
            type="button"
            data-testid="composer-menu-btn"
            aria-label="Więcej działań"
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((prev) => !prev)}
            className={`${ROUND} relative text-muted lit-tint/8 hover:text-fg`}
          >
            <span className={`transition-transform ${menuOpen ? "rotate-45" : ""}`}>
              <PlusIcon />
            </span>
            {searchFiles && <span className="absolute top-1.5 right-1.5 h-1.5 w-1.5 rounded-full bg-accent" />}
          </button>
          {menuOpen && (
            <div
              role="menu"
              aria-label="Więcej działań"
              data-testid="composer-menu"
              className="aether-tile-enter absolute bottom-full left-0 z-40 mb-2 w-72 max-w-full rounded-xl border border-edge-strong bg-menu p-1.5 text-xs"
            >
              {menuItem("Dodaj plik", <PaperclipIcon />, onAttachFile, { hint: "lub upuść", testId: "attach-document-btn", disabled: visionDisabled })}
              {menuItem("Zapytaj o moje pliki", <ClipboardIcon />, canAskDocs ? () => fill("/ask-docs ") : undefined, { hint: "/ask-docs" })}
              {menuItem("Tekst z ekranu", <ScanTextIcon />, onReadScreenText, { hint: "/ocr" })}
              {menuItem("Notatka głosowa", <MicIcon />, onVoiceNote, { hint: "/voice-note", disabled: voiceDisabled })}
              {menuItem(visionBusy ? "Analizuję ekran…" : "Analizuj ekran", <DockIcon />, onAnalyzeScreen, { hint: "lokalnie", testId: "vision-analyze-btn", disabled: visionDisabled || visionBusy })}
              {onToggleSearchFiles && (
                <button
                  type="button"
                  role="menuitemcheckbox"
                  aria-checked={searchFiles}
                  data-testid="search-files-toggle"
                  title="Pytania trafiają do Twoich folderów i notatek; fragmenty wychodzą do Gemini dopiero po zgodzie R2"
                  onClick={onToggleSearchFiles}
                  className="mt-1 flex w-full items-center justify-between gap-3 rounded-lg border-t border-edge px-3 py-2.5 text-left lit-tint/8"
                >
                  Szukaj w moich plikach
                  <span
                    aria-hidden="true"
                    className={`flex h-4 w-7 items-center rounded-full px-0.5 ${searchFiles ? "bg-accent" : "bg-tint/15"}`}
                  >
                    <span className={`h-3 w-3 rounded-full transition-transform ${searchFiles ? "translate-x-3 bg-on-accent" : "bg-fg"}`} />
                  </span>
                </button>
              )}
            </div>
          )}
        </div>

        <input
          ref={inputRef}
          type="text"
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            past.reset();
          }}
          onKeyDown={handleKeyDown}
          disabled={disabled && !clearOnly}
          aria-label="Polecenie dla AETHER"
          placeholder={
            onStop
              ? "AETHER odpowiada…"
              : disabled
                ? "Chwila…"
                : searchFiles
                  ? "Zapytaj o swoje pliki i notatki"
                  : "Napisz do AETHER lub wpisz /"
          }
          className="min-w-0 flex-1 bg-transparent px-1.5 py-2 text-sm text-fg placeholder:text-muted focus:outline-none disabled:cursor-not-allowed"
        />

        {microphone?.muted && <MicMutedMark className="hidden shrink-0 @md:block" />}
        {microphone && onToggleMicrophone && (
          <MicrophoneButton microphone={microphone} shortcut={microphoneShortcut} onToggle={onToggleMicrophone} className={ROUND} />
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
            className={`${ROUND} ${
              voiceSessionActive ? "bg-accent/25 text-accent-pale" : "text-muted lit-tint/8 hover:text-fg"
            }`}
          >
            <WaveIcon />
          </button>
        )}
        {onStop ? (
          <button
            type="button"
            aria-label="Zatrzymaj"
            title="Zatrzymaj odpowiedź"
            onClick={onStop}
            className={`${ROUND} bg-tint/15 text-fg lit-tint/12 ${waiting ? "aether-wait" : ""}`}
          >
            <StopIcon />
          </button>
        ) : (
          <button
            type="submit"
            aria-label={submitting ? "Wysyłanie…" : "Wyślij"}
            title="Wyślij (Enter)"
            disabled={!canSubmit}
            className={`${ROUND} bg-accent text-on-accent lit-accent-hover disabled:bg-tint/10 disabled:text-muted disabled:opacity-100 ${waiting ? "aether-wait" : ""}`}
          >
            <SendIcon />
          </button>
        )}
      </form>

      <p
        data-testid="command-gemini-status-bar"
        className="flex flex-wrap justify-center gap-x-1.5 px-3 text-center text-[11px] text-muted"
      >
        <button
          type="button"
          data-testid="gemini-hud-indicator"
          title="Ustawienia Gemini"
          onClick={onOpenAISettings}
          className={geminiReady ? "hover:text-fg" : "text-warn-text hover:text-fg"}
        >
          {geminiReady ? `Gemini · ${geminiModel ?? "gotowy"}` : "Gemini · Brak klucza"}
        </button>
        <span className="hidden @md:inline">· wykonywanie narzędzi i kontrola R0–R4 odbywa się lokalnie</span>
      </p>
    </div>
  );
}
