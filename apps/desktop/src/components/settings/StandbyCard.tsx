import { useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type {
  StandbyTestResult,
  VoiceSettingsUpdatePayload,
  VoiceStatusResponse,
} from "../../types/system";
import { Badge, Card, Row, SECONDARY_BUTTON, ToggleRow } from "./ui";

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
  return (
    <Card
      testId="standby-card"
      title="Tryb uśpienia"
      description="AETHER czeka na „Hej AETHER” (oraz opcjonalny krótki alias „AETHER”), a potem przez 8 sekund słucha polecenia. Rozpoznawanie działa tylko na tym komputerze: dźwięk nie jest zapisywany ani wysyłany."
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
        disabled={busy !== null || !voiceStatus.settings.voice_enabled || (!standby.available && !standby.enabled)}
        testId="standby-toggle"
        onChange={(next) => void toggle(next)}
      />
      <ToggleRow
        label="Uruchamiaj w trybie uśpienia przy starcie AETHER-a"
        description="Domyślnie wyłączone. Po włączeniu mikrofon otwiera się od razu po starcie aplikacji."
        checked={Boolean(voiceStatus.settings.standby_autostart)}
        disabled={locked}
        testId="standby-autostart-toggle"
        onChange={(next) => void onUpdate?.({ standby_autostart: next })}
      />
      <Row
        label="Sprawdź mikrofon i wymowę"
        description={
          busy === "test" ? "Powiedz teraz „Hej AETHER” (masz około 10 sekund)…" : "Test niczego nie uruchamia."
        }
      >
        <button
          type="button"
          data-testid="standby-test-btn"
          disabled={busy !== null || !standby.available || !transport.testStandby}
          onClick={() => void runTest()}
          className={SECONDARY_BUTTON}
        >
          {busy === "test" ? "Słucham…" : "Testuj wybudzanie"}
        </button>
      </Row>
      {lastPhrase && (
        <p data-testid="standby-last-phrase" className="text-fg/70">
          Ostatnio rozpoznane: „{lastPhrase}” {lastMatched ? "— wybudza" : "— nie wybudza"}
        </p>
      )}
      {test && <p className={test.matched ? "text-ok-text" : "text-warn-text"}>{test.message}</p>}
      {(error ?? standby.reason) && (
        <p role={error ? "alert" : undefined} className="text-warn-text">
          {error ?? standby.reason}
        </p>
      )}
    </Card>
  );
}
