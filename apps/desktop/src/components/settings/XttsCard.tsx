import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { VoiceStatusResponse, XttsConfigPayload, XttsStatus } from "../../types/system";
import { Badge, Card, FIELD, PRIMARY_BUTTON, Row, SECONDARY_BUTTON } from "./ui";

const VOICE_ID = "xtts_local:clone";
const TEST_SENTENCE = "Dzień dobry, tu AETHER. Tak brzmi lokalny klon głosu.";

interface XttsCardProps {
  transport: AetherTransport;
  onVoiceStatus: (status: VoiceStatusResponse) => void;
}

/** Separate from the cloud engines, so a rejected cloud key never affects it. */
export function XttsCard({ transport, onVoiceStatus }: XttsCardProps) {
  const [clone, setClone] = useState<XttsStatus | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    transport
      .getXtts?.()
      .then((next) => {
        if (!cancelled) {
          setClone(next);
          setUrl(next.url);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(errorText(err, "Nie udało się sprawdzić lokalnego klona."));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [transport]);

  if (!transport.getXtts || !transport.updateXtts) {
    return null;
  }

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await action();
    } catch (err) {
      setError(errorText(err, "Operacja nie powiodła się."));
    } finally {
      setBusy(false);
    }
  };

  const save = async (changes: XttsConfigPayload): Promise<XttsStatus> => {
    const next = await transport.updateXtts!(changes);
    setClone(next);
    if (changes.url !== undefined) {
      setUrl(next.url);
    }
    return next;
  };

  const speak = async () => {
    const { online, model_loaded } = await save({ url });
    const { status } = await transport.speakVoice({ text: TEST_SENTENCE, voice_id: VOICE_ID, wait: false });
    onVoiceStatus(status);
    setMessage(
      !online
        ? "Serwer jest wyłączony, więc zdanie czyta zapasowy głos lokalny. Klona włączysz skryptem start_voice_server.ps1."
        : model_loaded
          ? "Zdanie wysłane do lokalnego klona. Odezwie się po kilku sekundach."
          : "Serwer najpierw załaduje model, zwykle do pół minuty. Jeśli nie zdąży w minutę, zdanie przeczyta zapasowy głos lokalny. Wtedy zajrzyj do okna serwera: Coqui może tam czekać na zgodę na licencję."
    );
  };

  const disabled = busy || !clone;
  const samples = clone ? [...new Set([clone.voice, ...clone.voices])] : [];
  return (
    <Card
      testId="xtts-card"
      title="Lokalny klon (XTTS-v2 — offline)"
      description="100% offline: tekst trafia tylko do Twojego serwera na tym komputerze. AETHER go nie uruchamia. Gdy serwer nie odpowiada, czyta głos lokalny (Piper lub Windows). Ten głos wybierzesz wyżej, w polu „Głos lektora”."
      badge={
        <Badge testId="xtts-badge" health={!clone?.online ? "off" : clone.model_loaded ? "ok" : "warn"}>
          {!clone
            ? "sprawdzam…"
            : !clone.online
              ? "wyłączony"
              : (
                  <span className="tabular-nums">
                    {["online", clone.device, clone.model_loaded ? "model gotowy" : "model niezaładowany"]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                )}
        </Badge>
      }
    >
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => void (await save({ url })));
        }}
      >
        <label className="min-w-[220px] flex-1 font-medium">
          Adres serwera
          <input
            value={url}
            disabled={disabled}
            maxLength={100}
            spellCheck={false}
            placeholder="http://127.0.0.1:8770"
            onChange={(event) => setUrl(event.target.value)}
            className={`${FIELD} mt-1.5 block w-full`}
          />
        </label>
        <button type="submit" disabled={disabled} className={SECONDARY_BUTTON}>
          Zapisz i sprawdź
        </button>
      </form>
      <Row label="Język">
        <select
          aria-label="Język klona"
          value={clone?.language ?? "pl"}
          disabled={disabled}
          onChange={(event) => {
            const language = event.target.value as XttsStatus["language"];
            void run(async () => void (await save({ language })));
          }}
          className={FIELD}
        >
          <option value="pl">Polski</option>
          <option value="en">English</option>
        </select>
      </Row>
      <Row label="Próbka głosu">
        <select
          aria-label="Próbka głosu"
          value={clone?.voice ?? ""}
          disabled={disabled}
          onChange={(event) => {
            const voice = event.target.value;
            void run(async () => void (await save({ voice })));
          }}
          className={`${FIELD} max-w-[260px]`}
        >
          {samples.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      </Row>
      <div>
        <button type="button" disabled={disabled} onClick={() => void run(speak)} className={PRIMARY_BUTTON}>
          Powiedz testowe zdanie
        </button>
      </div>
      {message && <p role="status" className="text-fg/70">{message}</p>}
      {error && <p role="alert" className="text-danger-text">{error}</p>}
    </Card>
  );
}
