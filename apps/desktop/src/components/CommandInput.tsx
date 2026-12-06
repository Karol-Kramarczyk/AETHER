import { useState, type FormEvent, type KeyboardEvent } from "react";

interface CommandInputProps {
  onSubmit: (command: string) => Promise<void> | void;
  disabled: boolean;
  submitting: boolean;
  commandHistory: string[];
  errorMessage: string | null;
  cloudActive?: boolean;
  cloudNotice?: string | null;
  voiceSessionActive?: boolean;
  voiceBusy?: boolean;
  voiceDisabled?: boolean;
  voiceShortcut?: string;
  onToggleVoiceSession?: () => void;
  visionBusy?: boolean;
  visionDisabled?: boolean;
  onAnalyzeScreen?: () => void;
}

export function CommandInput({
  onSubmit,
  disabled,
  submitting,
  commandHistory,
  errorMessage,
  cloudActive = false,
  cloudNotice = null,
  voiceSessionActive = false,
  voiceBusy = false,
  voiceDisabled = false,
  voiceShortcut = "Ctrl+Shift+Space",
  onToggleVoiceSession,
  visionBusy = false,
  visionDisabled = false,
  onAnalyzeScreen,
}: CommandInputProps) {
  const [value, setValue] = useState("");
  const [historyIndex, setHistoryIndex] = useState<number>(-1);

  const trimmed = value.trim();
  const canSubmit = !disabled && !submitting && trimmed.length > 0;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSubmit) {
      return;
    }
    const nextCommand = trimmed;
    setValue("");
    setHistoryIndex(-1);
    await onSubmit(nextCommand);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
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
    <div className="w-full max-w-xl space-y-2.5">
      <form
        onSubmit={(e) => void handleSubmit(e)}
        className={`flex items-center gap-2 rounded-2xl border bg-[#191A20] p-2 shadow-lg transition focus-within:border-[#9275E8]/60 ${
          voiceSessionActive
            ? "border-[#9275E8]/70"
            : cloudActive
              ? "border-[#E5A93C]/40"
              : "border-white/10"
        }`}
      >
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
              : cloudActive
                ? "Wpisz polecenie (aktywny tryb chmury: Google Gemini)..."
                : "Wpisz polecenie, np. Uruchom diagnostykę systemu"
          }
          className="min-w-0 flex-1 bg-transparent px-3 py-2 text-sm text-[#F2F2F5] placeholder:text-[#F2F2F5]/40 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
        />
        {onAnalyzeScreen && (
          <button
            type="button"
            data-testid="vision-analyze-btn"
            aria-label="Analizuj ekran"
            title="Analizuj ekran na żądanie — lokalnie, bez nagrywania w tle"
            disabled={visionDisabled || visionBusy}
            onClick={onAnalyzeScreen}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-white/10 bg-[#101114] px-3 py-2 text-xs font-medium text-[#F2F2F5]/75 transition hover:border-[#9275E8]/50 hover:text-[#F2F2F5] disabled:cursor-not-allowed disabled:opacity-45"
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
                rx="2"
                stroke="currentColor"
                strokeWidth="1.6"
              />
              <path
                d="M7 17h6M10 14v3"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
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
            className={`inline-flex shrink-0 items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium transition disabled:cursor-not-allowed disabled:opacity-45 ${
              voiceSessionActive
                ? "border-[#9275E8]/70 bg-[#9275E8]/20 text-[#D4C7FC] hover:bg-[#9275E8]/30"
                : "border-white/10 bg-[#101114] text-[#F2F2F5]/75 hover:border-[#9275E8]/50 hover:text-[#F2F2F5]"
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
                strokeLinecap="round"
              />
            </svg>
            <span>{voiceSessionActive ? "Nasłuch" : "Głos"}</span>
          </button>
        )}
        <button
          type="submit"
          disabled={!canSubmit}
          className="shrink-0 rounded-xl bg-[#9275E8] px-4 py-2 text-xs font-semibold text-[#101114] transition hover:bg-[#A68EF0] disabled:cursor-not-allowed disabled:bg-white/10 disabled:text-[#F2F2F5]/40"
        >
          {submitting ? "Wysyłanie..." : "Wykonaj"}
        </button>
      </form>

      {cloudActive && (
        <div
          data-testid="command-cloud-indicator"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E5A93C]/35 bg-[#E5A93C]/10 px-3 py-1.5 text-[11px] text-[#F2C97D]"
        >
          <span className="inline-flex items-center gap-1.5 font-semibold">
            <span className="h-1.5 w-1.5 rounded-full bg-[#E5A93C]" />
            Chmura · Google Gemini
          </span>
          <span className="text-[#F2C97D]/85">
            {cloudNotice ?? "Zapytania AI są przesyłane poza komputer do Google AI Studio."}
          </span>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[11px] text-[#F2F2F5]/50">
        <div className="flex flex-wrap items-center gap-1.5">
          <span>Przykłady:</span>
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
              className="rounded-md border border-[#9275E8]/35 bg-[#9275E8]/10 px-2 py-0.5 text-[#C5B4FA] transition hover:bg-[#9275E8]/20 disabled:opacity-40"
            >
              {suggestion}
            </button>
          ))}
        </div>
        {commandHistory.length > 0 && <span>↑/↓ historia sesji</span>}
      </div>

      {errorMessage && (
        <p
          role="alert"
          className="rounded-xl border border-[#E05A6D]/35 bg-[#E05A6D]/10 px-3 py-2 text-xs text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}
    </div>
  );
}
