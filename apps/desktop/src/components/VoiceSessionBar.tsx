import { quoted } from "../services/i18n";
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
      className="aether-tile-enter aether-card w-full max-w-xl border border-accent/65 bg-surface px-4 py-3 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <span
            aria-hidden="true"
            className={`h-2.5 w-2.5 shrink-0 rounded-full ${
              voiceStatus.speaking
                ? "bg-accent-pale"
                : "bg-accent-soft"
            }`}
          />
          <div className="min-w-0">
            <p
              data-testid="voice-session-state-label"
              className="text-xs font-semibold text-fg"
            >
              {stateLabel}
            </p>
            <p className="text-[11px] text-muted">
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
            className="rounded-lg border border-warn/50 bg-warn/12 px-3 py-1.5 text-[11px] font-semibold text-warn-text transition hover:bg-warn/22 disabled:opacity-50"
          >
            Przerwij odpowiedź
          </button>
          <button
            type="button"
            data-testid="voice-stop-session-btn"
            disabled={busy}
            onClick={onStopSession}
            className="rounded-lg border border-danger/55 bg-danger/15 px-3 py-1.5 text-[11px] font-semibold text-danger-text transition hover:bg-danger/25 disabled:opacity-50"
          >
            Zakończ sesję
          </button>
        </div>
      </div>

      {noHardwareFallback && (
        <p
          data-testid="voice-fallback-notice"
          className="mt-2.5 rounded-lg border border-warn/35 bg-canvas px-3 py-1.5 text-[11px] text-warn-text"
        >
          Brak lokalnego mikrofonu / silnika STT w tym środowisku — sesja działa w trybie
          tekstowo-głosowym (wpisz polecenie poniżej, a odpowiedź zostanie obsłużona w sesji).
        </p>
      )}

      {voiceStatus.last_transcript && (
        <p
          data-testid="voice-last-transcript"
          className="mt-2 truncate rounded-lg border border-edge bg-canvas px-3 py-1.5 text-[11px] text-fg/75"
        >
          <span className="text-[11px] text-muted">
            Ostatnia wypowiedź:{" "}
          </span>
          <span data-no-i18n className="text-accent-text">{quoted(voiceStatus.last_transcript)}</span>
        </p>
      )}
    </section>
  );
}
