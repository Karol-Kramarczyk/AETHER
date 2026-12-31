import { useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { SttLanguage, VoiceSettingsUpdatePayload, VoiceStatusResponse } from "../../types/system";
import { Badge, Card, FIELD, PRIMARY_BUTTON, Row, ToggleRow } from "./ui";

const POLL_MS = 1000;
const LANGUAGES: Array<{ value: SttLanguage; label: string }> = [
  { value: "app", label: "Zgodny z językiem aplikacji" },
  { value: "pl", label: "Polski" },
  { value: "en", label: "Angielski" },
  { value: "auto", label: "Auto-detekcja (PL/EN)" },
];
const IN_USE = { pl: "Polski", en: "Angielski", auto: "Auto-detekcja (PL/EN)" } as const;

/** The engine that turns speech into text: its model, language and what it needs to work. */
export function SpeechRecognitionCard({
  transport,
  voiceStatus,
  locked,
  onUpdate,
  onVoiceStatus,
}: {
  transport: AetherTransport;
  voiceStatus: VoiceStatusResponse;
  locked: boolean;
  onUpdate?: (payload: VoiceSettingsUpdatePayload) => Promise<void> | void;
  onVoiceStatus: (status: VoiceStatusResponse) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const report = useRef(onVoiceStatus);
  report.current = onVoiceStatus;
  const stt = voiceStatus.stt;
  const downloading = Boolean(stt?.downloading);
  useEffect(() => {
    if (!downloading) {
      return;
    }
    const timer = window.setInterval(() => {
      transport.getVoiceStatus().then((next) => report.current(next)).catch(() => undefined);
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [downloading, transport]);

  if (!stt) {
    return null;
  }
  const download = async () => {
    setError(null);
    try {
      onVoiceStatus(await transport.downloadSpeechModel!());
    } catch (err) {
      setError(errorText(err, "Nie udało się rozpocząć pobierania modelu mowy."));
    }
  };
  const details = [stt.engine, stt.model, stt.compute_type, stt.beam_size && `beam ${stt.beam_size}`].filter(Boolean).join(" · ");
  const fastWake = voiceStatus.settings.fast_wake_stt ?? stt.fast_wake_stt ?? true;
  const wakeModelName = stt.wake_model ?? "tiny";
  const wakeBeam = stt.wake_beam_size ?? 1;
  const wakeModelDetails = fastWake
    ? [
        stt.engine,
        stt.wake_ready ? wakeModelName : `${wakeModelName} → ${stt.model ?? "small"}`,
        stt.compute_type,
        `beam ${wakeBeam}`,
      ]
        .filter(Boolean)
        .join(" · ")
    : details;
  const problem = error ?? stt.error;
  return (
    <Card
      testId="stt-card"
      title="Rozpoznawanie mowy"
      description="Mowę zamienia na tekst model na tym komputerze. Nagranie nie opuszcza pamięci RAM."
      badge={
        <Badge testId="stt-badge" health={stt.ready ? "ok" : "warn"}>
          {stt.ready ? "Gotowy" : stt.downloading ? "Pobieranie" : "Brak modelu"}
        </Badge>
      }
    >
      {!stt.ready && stt.installed && transport.downloadSpeechModel && (
        <div data-testid="stt-download-card" className="space-y-3">
          <p className="text-muted">
            Wielojęzyczny model faster-whisper {stt.model} pobiera się raz z Hugging Face. Do tego czasu AETHER działa bez
            rozpoznawania mowy.
          </p>
          <button
            type="button"
            data-testid="stt-download"
            disabled={downloading}
            onClick={() => void download()}
            className={PRIMARY_BUTTON}
          >
            {downloading ? `Pobieram model mowy… ${stt.percent ?? 0}%` : `Pobierz model mowy (~${stt.size_mb} MB)`}
          </button>
          {downloading && (
            <div
              role="progressbar"
              aria-label="Pobieranie modelu mowy"
              aria-valuenow={stt.percent ?? 0}
              aria-valuemin={0}
              aria-valuemax={100}
              className="h-1.5 overflow-hidden rounded-full bg-tint/10"
            >
              <div
                className="h-full w-full origin-left bg-accent transition-transform"
                style={{ transform: `scaleX(${(stt.percent ?? 0) / 100})` }}
              />
            </div>
          )}
        </div>
      )}
      <Row
        label="Język rozpoznawania"
        description="Wybierz Polski, gdy zawsze mówisz po polsku. Auto-detekcja sprawdza każdą wypowiedź i działa wolniej."
      >
        <select
          aria-label="Język rozpoznawania mowy"
          data-testid="stt-language-select"
          value={voiceStatus.settings.stt_language ?? "app"}
          disabled={locked}
          onChange={(e) => void onUpdate?.({ stt_language: e.target.value as SttLanguage })}
          className={FIELD}
        >
          {LANGUAGES.map((item) => (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          ))}
        </select>
      </Row>
      <ToggleRow
        label="Szybkie wybudzanie (dwustopniowy STT)"
        description="Lekki profil do wykrywania „Hej AETHER” (beam 1) i pełny model small do komend."
        checked={fastWake}
        disabled={locked}
        testId="fast-wake-stt-toggle"
        onChange={(fast_wake_stt) => void onUpdate?.({ fast_wake_stt })}
      />
      <dl data-testid="stt-details" className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
        <dt className="text-muted">Silnik i model</dt>
        <dd data-no-i18n className="text-right">{details}</dd>
        <dt className="text-muted">Model wybudzania</dt>
        <dd data-no-i18n data-testid="stt-wake-model" className="text-right">{wakeModelDetails}</dd>
        <dt className="text-muted">Model komend</dt>
        <dd data-no-i18n data-testid="stt-command-model" className="text-right">{details}</dd>
        <dt className="text-muted">Język w użyciu</dt>
        <dd className="text-right">{IN_USE[stt.language]}</dd>
        <dt className="text-muted">Częstotliwość mikrofonu</dt>
        <dd className="text-right tabular-nums">
          {stt.sample_rate ? `${stt.sample_rate} Hz → 16000 Hz` : "Poznasz ją po włączeniu mikrofonu"}
        </dd>
      </dl>
      {problem && (
        <p role="alert" className="text-danger-text">
          {problem}
        </p>
      )}
    </Card>
  );
}
