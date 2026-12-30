import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { getNativeShellStatus } from "../../services/tauriBridge";
import { VOICE_EFFECTS } from "../../services/slashCommands";
import type { VoiceSettingsUpdatePayload, VoiceStatusResponse } from "../../types/system";
import { MicrophoneCard } from "./MicrophoneCard";
import { SpeechRecognitionCard } from "./SpeechRecognitionCard";
import { SpeechTextCard } from "./SpeechTextCard";
import { StandbyCard } from "./StandbyCard";
import { TtsEnginesCard } from "./TtsEnginesCard";
import { XttsCard } from "./XttsCard";
import {
  Badge,
  Card,
  FIELD,
  PRIMARY_BUTTON,
  Row,
  SECONDARY_BUTTON,
  SliderField,
  StatusTile,
  ToggleRow,
} from "./ui";

const CLOUD_VOICE_SERVICES: Array<[prefix: string, service: string]> = [
  ["gemini:", "Google (Gemini TTS)"],
  ["elevenlabs:", "ElevenLabs"],
];

const ENGINE_NAMES: Record<string, string> = {
  supertonic: "Supertonic 3",
  gemini: "Gemini TTS",
  elevenlabs: "ElevenLabs",
  piper: "Piper",
  xtts_local: "XTTS-v2",
  "edge-tts": "Microsoft Edge TTS",
  "windows-sapi": "Windows SAPI5",
};

/** Which engine was really heard, and whether it stood in for the chosen voice. */
function heardVoice({ settings, last_engine, last_voice_id }: VoiceStatusResponse) {
  if (!last_engine) {
    return null;
  }
  const name = ENGINE_NAMES[last_engine] ?? last_engine;
  const voice = last_voice_id?.includes(":") ? last_voice_id.split(":")[1] : null;
  return {
    engine: voice ? `${name} · ${voice}` : name,
    fallback: Boolean(last_voice_id) && last_voice_id !== settings.default_voice_id,
  };
}

interface VoiceTabProps {
  transport?: AetherTransport;
  onVoiceStatus?: (status: VoiceStatusResponse) => void;
  onVoicesChanged?: () => void;
  voiceStatus: VoiceStatusResponse | null;
  updating: boolean;
  speaking: boolean;
  feedback: string | null;
  onUpdate?: (payload: VoiceSettingsUpdatePayload) => Promise<void> | void;
  onTestSpeak?: () => Promise<void> | void;
  onInterrupt?: () => Promise<void> | void;
}

export function VoiceTab({
  transport,
  onVoiceStatus,
  onVoicesChanged,
  voiceStatus,
  updating,
  speaking,
  feedback,
  onUpdate,
  onTestSpeak,
  onInterrupt,
}: VoiceTabProps) {
  const [shortcutTaken, setShortcutTaken] = useState(false);
  useEffect(() => {
    void getNativeShellStatus().then((shell) => setShortcutTaken(shell?.push_to_talk === false));
  }, []);

  if (!voiceStatus) {
    return (
      <Card
        testId="voice-settings-card"
        title="Głos niedostępny"
        description="Backend nie zwrócił stanu modułu głosu. Odśwież diagnostykę lub uruchom AETHER ponownie."
      />
    );
  }
  const { settings } = voiceStatus;
  const locked = updating || !onUpdate;
  const selectedVoice = voiceStatus.voices.find((v) => v.id === settings.default_voice_id);
  const cloudService =
    CLOUD_VOICE_SERVICES.find(([prefix]) => selectedVoice?.id.startsWith(prefix))?.[1] ??
    "Microsoft (Edge TTS)";
  const effect = settings.voice_effect ?? "aether_ai";
  const heard = heardVoice(voiceStatus);

  return (
    <div data-testid="voice-settings-card" className="space-y-4">
      <Card title="Czytanie na głos">
        <ToggleRow
          label="Czytaj odpowiedzi na głos"
          description="AETHER przeczyta każdą odpowiedź. Przerwiesz klawiszem Esc, przyciskiem Stop lub Kill-Switchem."
          checked={Boolean(settings.auto_speak_replies)}
          disabled={locked || !settings.voice_enabled}
          testId="voice-auto-speak-toggle"
          onChange={(next) => void onUpdate?.({ auto_speak_replies: next })}
        />
        <Row
          label="Głos lektora"
          description={
            <span data-testid="voice-privacy-label">
              {selectedVoice?.online
                ? `Wysyła czytany tekst do usługi ${cloudService}, z zamaskowanymi sekretami. Bez internetu mówi głos lokalny.`
                : "100% offline: tekst nie opuszcza komputera."}
            </span>
          }
        >
          <select
            aria-label="Wybór głosu domyślnego"
            data-testid="voice-default-select"
            value={settings.default_voice_id}
            disabled={locked}
            onChange={(e) => void onUpdate?.({ default_voice_id: e.target.value })}
            className={`${FIELD} max-w-[min(360px,45cqw)]`}
          >
            {voiceStatus.voices.map((voice) => (
              <option key={voice.id} value={voice.id}>
                {voice.name}
              </option>
            ))}
          </select>
        </Row>
        <div className="grid gap-5 @lg:grid-cols-2">
          <SliderField
            id="voice-rate-slider"
            label="Szybkość mówienia"
            testId="voice-rate-slider"
            valueTestId="voice-rate-value"
            valueLabel={`${settings.speech_rate.toFixed(1)}x`}
            min={0.5}
            max={2}
            step={0.1}
            value={settings.speech_rate}
            disabled={locked}
            onChange={(next) => void onUpdate?.({ speech_rate: next })}
          />
          <SliderField
            id="voice-volume-slider"
            label="Głośność"
            ariaLabel="Głośność głosu"
            testId="voice-volume-slider"
            valueTestId="voice-volume-value"
            valueLabel={`${Math.round(settings.volume * 100)}%`}
            min={0}
            max={100}
            step={5}
            value={Math.round(settings.volume * 100)}
            disabled={locked}
            onChange={(next) => void onUpdate?.({ volume: next / 100 })}
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="voice-test-speak-btn"
            disabled={updating || !onTestSpeak}
            onClick={() => void onTestSpeak?.()}
            className={PRIMARY_BUTTON}
          >
            Testuj głos
          </button>
          <button
            type="button"
            data-testid="voice-settings-interrupt-btn"
            disabled={!onInterrupt}
            onClick={() => void onInterrupt?.()}
            className={SECONDARY_BUTTON}
          >
            Stop
          </button>
          {speaking && <span className="text-accent-text">Mówię…</span>}
          {heard && (
            <span
              data-testid="voice-heard-engine"
              className={`rounded-md px-2 py-1 text-[11px] ${heard.fallback ? "bg-warn/12 text-warn-text" : "bg-ok/12 text-ok-text"}`}
            >
              {heard.fallback ? `Czyta zastępczo: ${heard.engine}` : `Czyta: ${heard.engine}`}
            </span>
          )}
        </div>
        {feedback && (
          <p data-testid="voice-feedback-banner" className="text-fg/70">
            {feedback}
          </p>
        )}
        {voiceStatus.last_error && (
          <p data-testid="voice-last-error" className="text-danger-text">
            {voiceStatus.last_error}
          </p>
        )}
      </Card>

      <Card
        title="Charakter głosu"
        description="Zmienia brzmienie każdego głosu na tym komputerze, bez wysyłania dźwięku. Nie dotyczy zapasowego głosu przeglądarki."
      >
        <div role="radiogroup" aria-label="Charakter głosu" className="grid gap-2 @lg:grid-cols-2">
          {VOICE_EFFECTS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="radio"
              aria-checked={effect === item.id}
              data-testid={`voice-effect-${item.id}`}
              disabled={locked}
              onClick={() => void onUpdate?.({ voice_effect: item.id })}
              className={`rounded-lg border p-3 text-left transition disabled:opacity-60 ${
                effect === item.id
                  ? "border-accent bg-accent/15"
                  : "border-edge bg-tint/4 hover:border-edge-strong"
              }`}
            >
              <span className="font-medium">{item.label}</span>
              <span className="mt-0.5 block leading-relaxed text-muted">{item.description}</span>
            </button>
          ))}
        </div>
        <div>
          <button
            type="button"
            data-testid="voice-effect-test-btn"
            disabled={updating || !onTestSpeak}
            onClick={() => void onTestSpeak?.()}
            className={SECONDARY_BUTTON}
          >
            Testuj charakter
          </button>
        </div>
      </Card>

      <SpeechTextCard settings={settings} locked={locked} onUpdate={onUpdate} />

      {transport && onVoiceStatus && (
        <XttsCard transport={transport} onVoiceStatus={onVoiceStatus} />
      )}

      {transport && onVoicesChanged && (
        <TtsEnginesCard transport={transport} onVoicesChanged={onVoicesChanged} />
      )}

      {transport && onVoiceStatus && (
        <SpeechRecognitionCard
          transport={transport}
          voiceStatus={voiceStatus}
          locked={locked}
          onUpdate={onUpdate}
          onVoiceStatus={onVoiceStatus}
        />
      )}

      {transport?.getInputDevices && (
        <MicrophoneCard transport={transport} voiceStatus={voiceStatus} locked={locked} onUpdate={onUpdate} />
      )}

      {transport && onVoiceStatus && (
        <StandbyCard
          transport={transport}
          voiceStatus={voiceStatus}
          locked={locked}
          onUpdate={onUpdate}
          onVoiceStatus={onVoiceStatus}
        />
      )}

      <Card
        title="Mikrofon i rozmowa"
        description={
          voiceStatus.wake_monitor_active
            ? "Mikrofon nasłuchuje teraz tylko wybudzenia. Dźwięk zostaje w pamięci RAM tego komputera."
            : "Mikrofon jest wyłączony do czasu, aż rozpoczniesz sesję lub włączysz wybudzanie."
        }
        badge={
          <Badge
            testId="voice-status-badge"
            health={voiceStatus.session_active || voiceStatus.wake_monitor_active ? "ok" : "off"}
          >
            {voiceStatus.session_active
              ? voiceStatus.speaking
                ? "Sesja aktywna · Mówi"
                : "Sesja aktywna · Nasłuch"
              : voiceStatus.wake_monitor_active
                ? "Czeka na wybudzenie"
                : "Mikrofon wyłączony"}
          </Badge>
        }
      >
        <ToggleRow
          label="Tryb głosowy"
          ariaLabel="Tryb głosowy dostępny"
          description="Wyłączenie natychmiast kończy sesję i zwalnia mikrofon."
          checked={settings.voice_enabled}
          disabled={locked}
          testId="voice-enabled-toggle"
          onChange={(next) => void onUpdate?.({ voice_enabled: next })}
        />
        <ToggleRow
          label="Tryb rozmowy"
          ariaLabel="Conversation Mode"
          description="Po odpowiedzi AETHER słucha dalej, aż zakończysz sesję. Wyłączony: jedna wypowiedź na sesję."
          checked={settings.conversation_mode}
          disabled={locked}
          testId="voice-conversation-mode-toggle"
          onChange={(next) => void onUpdate?.({ conversation_mode: next })}
        />
        <Row
          label="Push-to-Talk"
          description="Włącza i wyłącza sesję z każdego programu. Mów, a krótka pauza wyśle polecenie."
        >
          <kbd data-testid="voice-shortcut-display" className="rounded bg-tint/8 px-2 py-1 font-mono">
            {settings.push_to_talk_shortcut}
          </kbd>
        </Row>
        {shortcutTaken && (
          <p data-testid="voice-shortcut-taken" className="text-warn-text">
            Inny program używa już tego skrótu, więc działa on tylko w oknie AETHER-a. Zamknij tamten program i uruchom
            AETHER ponownie.
          </p>
        )}
      </Card>

      <Card
        title="Inne sposoby wybudzania"
        description="Domyślnie wyłączone. Po włączeniu mikrofon jest stale otwarty, ale dźwięk analizuje tylko procesor tego komputera."
      >
        {voiceStatus.wake_monitor_reason && (
          <p data-testid="wake-monitor-reason" className="text-warn-text">
            {voiceStatus.wake_monitor_reason}
          </p>
        )}
        <ToggleRow
          label="Podwójne klaśnięcie"
          description="Dwa krótkie klaśnięcia w odstępie 150–600 ms rozpoczynają sesję."
          checked={Boolean(settings.double_clap_enabled)}
          disabled={locked}
          testId="voice-double-clap-toggle"
          onChange={(next) => void onUpdate?.({ double_clap_enabled: next })}
        />
        <SliderField
          id="voice-clap-sens"
          label="Czułość klaśnięcia"
          testId="voice-clap-sensitivity-slider"
          valueLabel={`${Math.round((settings.clap_sensitivity ?? 0.6) * 100)}%`}
          min={10}
          max={100}
          step={5}
          value={Math.round((settings.clap_sensitivity ?? 0.6) * 100)}
          disabled={locked}
          onChange={(next) => void onUpdate?.({ clap_sensitivity: next / 100 })}
        />
      </Card>

      <Card title="Wykryte urządzenia i silniki">
        <div className="grid gap-2 @lg:grid-cols-2">
          <StatusTile
            testId="voice-diag-audio-output"
            label="Głośnik"
            ok={voiceStatus.audio_output_available}
            status={
              voiceStatus.audio_output_available
                ? (voiceStatus.audio_output_device ?? "Dostępny")
                : "Brak urządzenia"
            }
            detail={voiceStatus.audio_output_available ? null : voiceStatus.audio_output_reason}
          />
          <StatusTile
            testId="voice-diag-audio-input"
            label="Mikrofon"
            ok={voiceStatus.audio_input_available}
            status={
              voiceStatus.audio_input_available
                ? (voiceStatus.audio_input_device ?? "Dostępny")
                : "Brak urządzenia"
            }
            detail={voiceStatus.audio_input_reason}
          />
          <StatusTile
            testId="voice-diag-tts"
            label={`Synteza mowy (${voiceStatus.tts_engine.name})`}
            ok={voiceStatus.tts_engine.available}
            status={voiceStatus.tts_engine.available ? "Gotowy" : "Tryb fallback"}
            detail={voiceStatus.tts_engine.reason}
          />
          <StatusTile
            testId="voice-diag-stt"
            label={`Rozpoznawanie mowy (${voiceStatus.stt_engine.name})`}
            ok={voiceStatus.stt_engine.available}
            status={voiceStatus.stt_engine.available ? "Gotowy" : "Niedostępny"}
            detail={voiceStatus.stt_engine.reason}
          />
        </div>
      </Card>
    </div>
  );
}
