import { useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import { quoted } from "../../services/i18n";
import type {
  StandbyTestResult,
  VoiceSettingsUpdatePayload,
  VoiceStatusResponse,
} from "../../types/system";
import { LevelMeter } from "./MicrophoneCard";
import { Badge, Card, Row, SECONDARY_BUTTON, SliderField, ToggleRow } from "./ui";

interface StandbyCardProps {
  transport: AetherTransport;
  voiceStatus: VoiceStatusResponse;
  locked: boolean;
  onUpdate?: (payload: VoiceSettingsUpdatePayload) => Promise<void> | void;
  onVoiceStatus: (status: VoiceStatusResponse) => void;
}

export function StandbyCard({
  transport,
  voiceStatus,
  locked,
  onUpdate,
  onVoiceStatus,
}: StandbyCardProps) {
  const [busy, setBusy] = useState<"toggle" | "test" | null>(null);
  const [test, setTest] = useState<StandbyTestResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const standby = voiceStatus.standby;
  if (!standby || !transport.setStandby) {
    return null;
  }

  const toggle = async (next: boolean) => {
    setBusy("toggle");
    setError(null);
    try {
      onVoiceStatus(await transport.setStandby!(next));
    } catch (err) {
      setError(errorText(err, "Nie udało się przełączyć trybu uśpienia."));
    } finally {
      setBusy(null);
    }
  };

  const runTest = async () => {
    setBusy("test");
    setError(null);
    setTest(null);
    try {
      setTest(await transport.testStandby!());
      onVoiceStatus(await transport.getVoiceStatus());
    } catch (err) {
      setError(errorText(err, "Test wybudzania nie powiódł się."));
    } finally {
      setBusy(null);
    }
  };

  const lastPhrase = test ? test.heard : standby.last_phrase;
  const lastMatched = test ? test.matched : standby.last_matched;
  const { settings } = voiceStatus;
  const sensitivity = Math.round((settings.wake_word_sensitivity ?? 0.55) * 100);
  return (
    <Card
      testId="standby-card"
      title="Tryb uśpienia"
      description="AETHER czeka na „Hej AETHER” lub „Hey AETHER”, a potem przez 8 sekund słucha polecenia. Rozpoznawanie działa tylko na tym komputerze: dźwięk nie jest zapisywany ani wysyłany."
      badge={
        <Badge testId="standby-badge" health={standby.listening ? "ok" : "off"}>
          {standby.listening ? "Czeka na „Hej AETHER”" : "Wyłączony"}
        </Badge>
      }
    >
      <ToggleRow
        label="Tryb uśpienia («Hej AETHER»)"
        description="Do zamknięcia AETHER-a. Kill-Switch i „Wstrzymaj nasłuch” wyłączają go i zwalniają mikrofon."
        checked={standby.enabled}
        disabled={busy !== null || !settings.voice_enabled || (!standby.available && !standby.enabled)}
        testId="standby-toggle"
        onChange={(next) => void toggle(next)}
      />
      <ToggleRow
        label="Uruchamiaj w trybie uśpienia przy starcie AETHER-a"
        description="Domyślnie wyłączone. Po włączeniu mikrofon otwiera się od razu po starcie aplikacji."
        checked={Boolean(settings.standby_autostart)}
        disabled={locked}
        testId="standby-autostart-toggle"
        onChange={(next) => void onUpdate?.({ standby_autostart: next })}
      />
      <ToggleRow
        label="Krótki alias „AETHER”"
        description="Wybudza też samo „AETHER”, bez „Hej”. Wyłącz, jeśli zdarzają się fałszywe wybudzenia."
        checked={settings.wake_alias_enabled ?? true}
        disabled={locked}
        testId="voice-wake-alias-toggle"
        onChange={(next) => void onUpdate?.({ wake_alias_enabled: next })}
      />
      <SliderField
        id="voice-wake-sens"
        label="Czułość wybudzania"
        testId="voice-wake-sensitivity-slider"
        valueLabel={`${sensitivity}%`}
        min={10}
        max={100}
        step={5}
        value={sensitivity}
        disabled={locked}
        onChange={(next) => void onUpdate?.({ wake_word_sensitivity: next / 100 })}
      />
      <Row
        label="Sprawdź mikrofon i wymowę"
        description={busy === "test" ? "Powiedz teraz „Hej AETHER”…" : "Nagrywa 3 sekundy w pamięci i niczego nie uruchamia."}
      >
        <button
          type="button"
          data-testid="standby-test-btn"
          disabled={busy !== null || !standby.available || !transport.testStandby}
          onClick={() => void runTest()}
          className={SECONDARY_BUTTON}
        >
          {busy === "test" ? "Słucham…" : "Testuj wybudzanie (3 s)"}
        </button>
      </Row>
      {busy === "test" && transport.streamInputLevel && (
        <LevelMeter transport={transport} onError={() => undefined} />
      )}
      {lastPhrase && (
        <p data-testid="standby-last-phrase" className="text-fg/70">
          Ostatnio rozpoznane: „{lastPhrase}” {lastMatched ? "— wybudza" : "— nie wybudza"}
        </p>
      )}
      {test && <p data-testid="standby-test-result" role="status" className={test.matched ? "text-ok-text" : "text-warn-text"}>{test.message}</p>}
      {test?.transcript && (
        <p data-testid="standby-test-transcript" className="text-fg/70">
          <span>{test.language === "en" ? "Rozpoznany tekst (angielski):" : "Rozpoznany tekst (polski):"}</span>{" "}
          <span data-no-i18n className="text-fg">{quoted(test.transcript)}</span>
        </p>
      )}
      {(error ?? standby.reason) && (
        <p role={error ? "alert" : undefined} className="text-warn-text">
          {error ?? standby.reason}
        </p>
      )}
    </Card>
  );
}
