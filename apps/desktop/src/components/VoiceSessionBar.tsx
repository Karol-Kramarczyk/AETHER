import type { VoiceStatusResponse } from "../types/system";

interface VoiceSessionBarProps {
  voiceStatus: VoiceStatusResponse;
  busy: boolean;
  browserSttSupported: boolean;
  onInterrupt: () => void;
  onStopSession: () => void;
}

function getVoiceStateLabel(voiceStatus: VoiceStatusResponse): string {
  if (voiceStatus.speaking || voiceStatus.state === "speaking") {
    return "Mówię...";
  }
  if (voiceStatus.state === "processing") {
    return "Przetwarzanie mowy...";
  }
  if (voiceStatus.conversation_mode) {
    return "Nasłuchuję · Tryb rozmowy";
  }
  return "Nasłuchuję...";
}

export function VoiceSessionBar({
  voiceStatus,
  busy,
  browserSttSupported,
  onInterrupt,
  onStopSession,
}: VoiceSessionBarProps) {
  if (!voiceStatus.session_active) {
    return null;
  }

  const stateLabel = getVoiceStateLabel(voiceStatus);
  const noHardwareFallback = !voiceStatus.audio_input_available && !browserSttSupported;

  return (
    <section
      aria-label="Aktywna sesja głosowa"
      data-testid="voice-session-bar"
      data-voice-state={voiceStatus.state}
      className="aether-tile-enter aether-tactical-panel aether-chamfer-sm w-full max-w-xl border border-accent/65 bg-[#13151B] px-4 py-3 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <span
            aria-hidden="true"
            className={`h-2.5 w-2.5 shrink-0 rotate-45 ${
              voiceStatus.speaking
                ? "bg-accent-pale shadow-[0_0_12px_var(--color-accent-soft)]"
                : "bg-accent-soft shadow-[0_0_12px_var(--color-accent)]"
            }`}
          />
          <div className="min-w-0">
            <p
              data-testid="voice-session-state-label"
              className="font-mono text-xs font-semibold uppercase tracking-[0.14em] text-[#F2F2F5]"
            >
              {stateLabel}
            </p>
            <p className="text-[11px] text-[#F2F2F5]/55">
              {voiceStatus.conversation_mode
                ? "Po odpowiedzi AETHER kontynuuje nasłuchiwanie do zakończenia sesji."
                : "Jednorazowa sesja głosowa (Push-to-Talk)."}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="voice-interrupt-btn"
            disabled={busy}
            onClick={onInterrupt}
            className="aether-cut-sm border border-[#E5A93C]/50 bg-[#E5A93C]/12 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2C97D] transition hover:bg-[#E5A93C]/22 disabled:opacity-50"
          >
            Przerwij odpowiedź
          </button>
          <button
            type="button"
            data-testid="voice-stop-session-btn"
            disabled={busy}
            onClick={onStopSession}
            className="aether-cut-sm border border-[#E05A6D]/55 bg-[#E05A6D]/15 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/25 disabled:opacity-50"
          >
            Zakończ sesję
          </button>
        </div>
      </div>

      {noHardwareFallback && (
        <p
          data-testid="voice-fallback-notice"
          className="mt-2.5 rounded-[3px] border border-[#E5A93C]/35 bg-[#0A0B0E] px-3 py-1.5 text-[11px] text-[#F2C97D]"
        >
          Brak lokalnego mikrofonu / silnika STT w tym środowisku — sesja działa w trybie
          tekstowo-głosowym (wpisz polecenie poniżej, a odpowiedź zostanie obsłużona w sesji).
        </p>
      )}

      {voiceStatus.last_transcript && (
        <p
          data-testid="voice-last-transcript"
          className="mt-2 truncate rounded-[3px] border border-white/10 bg-[#0A0B0E] px-3 py-1.5 text-[11px] text-[#F2F2F5]/75"
        >
          <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/50">
            Ostatnia wypowiedź:{" "}
          </span>
          <span className="text-accent-text">„{voiceStatus.last_transcript}”</span>
        </p>
      )}
    </section>
  );
}
