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
      className="aether-tile-enter w-full max-w-xl rounded-2xl border border-[#9275E8]/45 bg-[#191A20] px-4 py-3 text-xs shadow-lg"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <span
            aria-hidden="true"
            className={`h-2.5 w-2.5 shrink-0 rounded-full ${
              voiceStatus.speaking
                ? "bg-[#C5B4FA] shadow-[0_0_10px_#9275E8]"
                : "bg-[#9275E8] shadow-[0_0_10px_#9275E8]"
            }`}
          />
          <div className="min-w-0">
            <p data-testid="voice-session-state-label" className="font-semibold text-[#F2F2F5]">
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
            className="rounded-lg border border-[#E5A93C]/40 bg-[#E5A93C]/10 px-3 py-1.5 text-xs font-medium text-[#F2C97D] transition hover:bg-[#E5A93C]/20 disabled:opacity-50"
          >
            Przerwij odpowiedź
          </button>
          <button
            type="button"
            data-testid="voice-stop-session-btn"
            disabled={busy}
            onClick={onStopSession}
            className="rounded-lg border border-[#E05A6D]/45 bg-[#E05A6D]/15 px-3 py-1.5 text-xs font-medium text-[#F4A6B0] transition hover:bg-[#E05A6D]/25 disabled:opacity-50"
          >
            Zakończ sesję
          </button>
        </div>
      </div>

      {noHardwareFallback && (
        <p
          data-testid="voice-fallback-notice"
          className="mt-2.5 rounded-lg border border-[#E5A93C]/30 bg-[#101114] px-3 py-1.5 text-[11px] text-[#F2C97D]"
        >
          Brak lokalnego mikrofonu / silnika STT w tym środowisku — sesja działa w trybie
          tekstowo-głosowym (wpisz polecenie poniżej, a odpowiedź zostanie obsłużona w sesji).
        </p>
      )}

      {voiceStatus.last_transcript && (
        <p
          data-testid="voice-last-transcript"
          className="mt-2 truncate rounded-lg bg-[#101114] px-3 py-1.5 text-[11px] text-[#F2F2F5]/75"
        >
          Ostatnia wypowiedź: <span className="text-[#C5B4FA]">„{voiceStatus.last_transcript}”</span>
        </p>
      )}
    </section>
  );
}
