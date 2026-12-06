import { useState, type FormEvent, type KeyboardEvent } from "react";

interface CommandInputProps {
  onSubmit: (command: string) => Promise<void> | void;
  disabled: boolean;
  submitting: boolean;
  commandHistory: string[];
  errorMessage: string | null;
  cloudActive?: boolean;
  cloudNotice?: string | null;
}

export function CommandInput({
  onSubmit,
  disabled,
  submitting,
  commandHistory,
  errorMessage,
  cloudActive = false,
  cloudNotice = null,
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
          cloudActive ? "border-[#E5A93C]/40" : "border-white/10"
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
