import { useEffect, useRef, type FormEvent, type RefObject } from "react";
import type { AetherTransport } from "../services/apiClient";
import { useDraft, type Draft } from "../services/draft";
import { getLanguage } from "../services/i18n";
import { instantAnswers } from "../services/instantAnswer";
import { isClearCommand, isMuteCommand } from "../services/slashCommands";
import { usePromptHistory } from "../services/usePromptHistory";
import { useSlashCompletion } from "../services/useSlashCompletion";
import { ActionRow, type QuickAction } from "./ActionRow";
import { SendIcon, StopIcon } from "./icons";
import { InstantAnswers } from "./InstantAnswers";
import { SlashSuggestions } from "./SlashSuggestions";

export interface QuickCommandBarProps {
  draft?: Draft;
  history: string[];
  actions: QuickAction[];
  onSubmit: (command: string) => void;
  /** AETHER is busy: the text stays in the field. */
  disabled?: boolean;
  /** Only `/clear` can be sent, even when `disabled`. */
  clearOnly?: boolean;
  /** No answer yet; the button breathes calmly. */
  waiting?: boolean;
  /** Given while AETHER speaks or writes; replaces the send button. */
  onStop?: () => void;
  transport?: AetherTransport;
  /** Copies the result of a calculation or a conversion; without it nothing is counted here. */
  onCopyAnswer?: (value: string) => void;
}

/** Two rows by the Orb: a command field above five icons. */
export function QuickCommandBar({
  draft,
  history,
  actions,
  onSubmit,
  disabled = false,
  clearOnly = false,
  waiting = false,
  onStop,
  transport,
  onCopyAnswer,
  inputRef,
  framed = true,
}: QuickCommandBarProps & {
  /** Given when the parent decides about the focus. */
  inputRef?: RefObject<HTMLInputElement | null>;
  framed?: boolean;
}) {
  const [value, setValue] = useDraft(draft);
  const past = usePromptHistory(setValue, history);
  const ownRef = useRef<HTMLInputElement | null>(null);
  const field = inputRef ?? ownRef;
  const focusesItself = !inputRef;
  useEffect(() => {
    if (focusesItself) {
      ownRef.current?.focus();
    }
  }, [focusesItself]);

  const answers = onCopyAnswer && !past.browsing ? instantAnswers(value, getLanguage()) : [];
  const copy = (answer: string) => {
    setValue("");
    past.reset();
    onCopyAnswer?.(answer);
  };

  const send = (text: string) => {
    if (answers.length > 0) {
      // Counted on this computer, so there is nothing to ask AETHER about, also while it is busy.
      return copy(answers[0].value);
    }
    const command = text.trim();
    if (isMuteCommand(command) || (clearOnly ? isClearCommand(command) : command && !disabled)) {
      setValue("");
      past.reset();
      onSubmit(command);
    }
  };
  const slash = useSlashCompletion(value, setValue, send, transport);

  return (
    <div
      data-testid="quick-command-bar"
      className={`w-full space-y-1.5 text-xs text-fg ${framed ? "aether-float aether-tile-enter rounded-[16px] p-2" : ""}`}
    >
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          send(value);
        }}
        className="flex items-center gap-1.5"
      >
        <input
          ref={field}
          type="text"
          data-testid="quick-command-input"
          aria-label="Szybkie polecenie dla AETHER"
          autoComplete="off"
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            past.reset();
          }}
          onKeyDown={(e) => {
            // An open list of commands comes first, but browsing the history must not jump into it.
            if (past.browsing || !slash.onKeyDown(e)) {
              past.onKeyDown(e);
            }
          }}
          placeholder="Napisz do AETHER lub wpisz /…"
          className="min-w-0 flex-1 bg-transparent px-2 py-1.5 text-[13px] placeholder:text-muted focus:outline-none focus-visible:outline-none"
        />
        {onStop ? (
          <button
            type="button"
            aria-label="Zatrzymaj"
            title="Zatrzymaj (Esc)"
            onClick={onStop}
            className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-tint/15 lit-tint/12 ${waiting ? "aether-wait" : ""}`}
          >
            <StopIcon />
          </button>
        ) : (
          <button
            type="submit"
            aria-label={answers.length > 0 ? "Kopiuj wynik" : "Wyślij"}
            title={answers.length > 0 ? "Kopiuj wynik (Enter)" : "Wyślij (Enter)"}
            disabled={answers.length === 0 && (disabled || !value.trim())}
            className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-tint/10 text-accent-text lit-tint/11 disabled:text-muted ${waiting ? "aether-wait" : ""}`}
          >
            <SendIcon />
          </button>
        )}
      </form>
      <InstantAnswers answers={answers} onCopy={copy} />
      {!past.browsing && (
        <SlashSuggestions suggestions={slash.suggestions} selected={slash.selected} onChoose={slash.choose} />
      )}
      <ActionRow actions={actions} />
    </div>
  );
}
