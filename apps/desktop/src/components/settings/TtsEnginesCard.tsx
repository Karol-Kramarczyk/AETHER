import { useCallback, useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { TTSOverview } from "../../types/system";
import { Card, FIELD, PRIMARY_BUTTON, Row, SECONDARY_BUTTON, StatusDot } from "./ui";

const DOWNLOAD_POLL_MS = 1000;

interface TtsEnginesCardProps {
  transport: AetherTransport;
  /** The list of voices depends on models, keys and downloads made here. */
  onVoicesChanged: () => void;
}

export function TtsEnginesCard({ transport, onVoicesChanged }: TtsEnginesCardProps) {
  const [tts, setTts] = useState<TTSOverview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [voiceId, setVoiceId] = useState("");

  const show = useCallback((next: TTSOverview) => {
    setTts(next);
    setVoiceId(next.elevenlabs.voice_id ?? "");
  }, []);

  useEffect(() => {
    let cancelled = false;
    transport
      .getTTS?.()
      .then((next) => {
        if (!cancelled) {
          show(next);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(errorText(err, "Nie udało się odczytać silników głosu."));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [show, transport]);

  const downloading = Boolean(tts?.piper.voices.some((voice) => voice.downloading));
  useEffect(() => {
    if (!downloading) {
      return;
    }
    const timer = window.setInterval(() => {
      transport
        .getTTS?.()
        .then((next) => {
          setTts(next);
          if (!next.piper.voices.some((voice) => voice.downloading)) {
            onVoicesChanged();
          }
        })
        .catch(() => undefined);
    }, DOWNLOAD_POLL_MS);
    return () => window.clearInterval(timer);
  }, [downloading, onVoicesChanged, transport]);

  const run = async (action: () => Promise<TTSOverview>): Promise<boolean> => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const next = await action();
      show(next);
      setMessage(next.message);
      onVoicesChanged();
      return true;
    } catch (err) {
      setError(errorText(err, "Nie udało się zapisać ustawień głosu."));
      return false;
    } finally {
      setBusy(false);
    }
  };

  if (!transport.getTTS) {
    return null;
  }
  const { updateTTS, findGeminiTTSModels, findElevenLabsVoices, downloadPiperVoice } = transport;
  return (
    <Card
      testId="tts-engines-card"
      title="Silniki głosu"
      description="Głos wybierasz wyżej, w polu „Głos lektora”. Gdy usługa w chmurze zawiedzie, zdanie przeczyta głos lokalny."
    >
      {tts && (
        <>
          <ul className="divide-y divide-white/6">
            {tts.engines.map((engine) => (
              <li
                key={engine.id}
                data-testid={`tts-engine-${engine.id}`}
                className="flex items-center justify-between gap-3 py-2.5"
              >
                <div className="min-w-0">
                  <p className="flex items-center gap-2 font-medium">
                    <StatusDot health={engine.ready ? "ok" : "off"} />
                    {engine.name}
                  </p>
                  <p className="mt-0.5 text-[#F2F2F5]/55">{engine.detail}</p>
                </div>
                <span
                  className={`shrink-0 rounded-md px-2 py-0.5 text-[11px] ${
                    engine.privacy === "offline"
                      ? "bg-[#5AC89A]/12 text-[#7FDAB3]"
                      : "bg-[#E5A93C]/12 text-[#F2C97D]"
                  }`}
                >
                  {engine.privacy === "offline" ? "100% offline" : "Wysyła czytany tekst do chmury"}
                </span>
              </li>
            ))}
          </ul>

          <Row
            label="Gemini: model głosu"
            description="Używa klucza z zakładki AI / Gemini. Lista pochodzi z Twojego konta."
          >
            <div className="flex flex-wrap justify-end gap-2">
              {tts.gemini.models.length > 0 && (
                <select
                  aria-label="Model głosu Gemini"
                  data-testid="gemini-tts-model"
                  value={tts.gemini.model ?? ""}
                  disabled={busy}
                  onChange={(e) => {
                    const model = e.target.value;
                    void run(() => updateTTS!({ gemini_tts_model: model }));
                  }}
                  className={FIELD}
                >
                  {!tts.gemini.model && <option value="">Wybierz model</option>}
                  {tts.gemini.models.map((model) => (
                    <option key={model} value={model}>
                      {model}
                    </option>
                  ))}
                </select>
              )}
              <button
                type="button"
                data-testid="gemini-tts-discover"
                disabled={busy || !tts.gemini.key_configured}
                onClick={() => void run(findGeminiTTSModels!)}
                className={SECONDARY_BUTTON}
              >
                Sprawdź dostępne modele TTS
              </button>
            </div>
          </Row>

          <form
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              void run(() =>
                updateTTS!({
                  elevenlabs_voice_id: voiceId.trim(),
                  ...(apiKey.trim() ? { elevenlabs_api_key: apiKey.trim() } : {}),
                })
              ).then((saved) => saved && setApiKey(""));
            }}
          >
            <p className="font-medium">ElevenLabs (opcjonalnie)</p>
            <p className="text-[#F2F2F5]/55">
              Klucz trafia do magazynu sekretów w backendzie i nie jest już pokazywany.
            </p>
            <div className="flex flex-wrap gap-2">
              <input
                type="password"
                autoComplete="off"
                aria-label="Klucz API ElevenLabs"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={tts.elevenlabs.key_configured ? "Klucz zapisany" : "Klucz API"}
                className={`${FIELD} min-w-0 flex-1`}
              />
              <input
                aria-label="Voice ID ElevenLabs"
                value={voiceId}
                onChange={(e) => setVoiceId(e.target.value)}
                placeholder="Voice ID"
                className={`${FIELD} min-w-0 flex-1`}
              />
              <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
                Zapisz
              </button>
            </div>
            {tts.elevenlabs.key_configured && (
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void run(findElevenLabsVoices!)}
                  className={SECONDARY_BUTTON}
                >
                  Pobierz głosy z konta
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void run(() => updateTTS!({ clear_elevenlabs_api_key: true }))}
                  className={SECONDARY_BUTTON}
                >
                  Usuń klucz
                </button>
              </div>
            )}
          </form>

          <div className="space-y-2">
            <p className="font-medium">Piper: polskie głosy offline</p>
            {tts.piper.installed ? (
              tts.piper.voices.map((voice) => (
                <Row
                  key={voice.id}
                  label={voice.name}
                  description={voice.error ?? (voice.installed ? "Pobrany, działa bez internetu." : null)}
                >
                  {voice.installed ? (
                    <span className="text-[#7FDAB3]">Gotowy</span>
                  ) : (
                    <button
                      type="button"
                      data-testid={`piper-download-${voice.id}`}
                      disabled={busy || voice.downloading}
                      onClick={() => void run(() => downloadPiperVoice!(voice.id))}
                      className={SECONDARY_BUTTON}
                    >
                      {voice.downloading
                        ? `Pobieram… ${voice.percent ?? 0}%`
                        : `Pobierz (ok. ${voice.size_mb} MB)`}
                    </button>
                  )}
                </Row>
              ))
            ) : (
              <p className="text-[#F2F2F5]/55">Pakiet piper-tts nie jest zainstalowany w backend\.venv.</p>
            )}
          </div>
        </>
      )}
      {message && <p className="text-[#7FDAB3]">{message}</p>}
      {error && (
        <p role="alert" className="text-[#F4A6B0]">
          {error}
        </p>
      )}
    </Card>
  );
}
