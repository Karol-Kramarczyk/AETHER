import { useCallback, useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { InputDevice, VoiceSettingsUpdatePayload, VoiceStatusResponse } from "../../types/system";
import { Card, FIELD, Row, SECONDARY_BUTTON } from "./ui";

const CLIPPING_SHOWN_MS = 2500;

/** Live microphone level. Runs only while mounted; the bar moves with `transform`, without rendering React. */
export function LevelMeter({
  transport,
  onSilent,
  onClipping,
  onError,
}: {
  transport: AetherTransport;
  onSilent?: (silent: boolean) => void;
  onClipping?: (clipping: boolean) => void;
  onError: (message: string) => void;
}) {
  const bar = useRef<HTMLSpanElement>(null);
  const meter = useRef<HTMLDivElement>(null);
  const handlers = useRef({ onSilent, onClipping, onError });
  useEffect(() => {
    handlers.current = { onSilent, onClipping, onError };
  });

  useEffect(() => {
    const abort = new AbortController();
    let silent: boolean | null = null;
    let clippedAt = 0;
    let clipping = false;
    transport.streamInputLevel?.((reading) => {
      if (bar.current) {
        bar.current.style.transform = `scaleX(${reading.level})`;
      }
      meter.current?.setAttribute("aria-valuenow", String(Math.round(reading.level * 100)));
      if (reading.silent !== silent) {
        silent = reading.silent;
        handlers.current.onSilent?.(silent);
      }
      // One loud word is enough to say it, and the warning stays long enough to be read.
      clippedAt = reading.clipping ? performance.now() : clippedAt;
      const loud = clippedAt > 0 && performance.now() - clippedAt < CLIPPING_SHOWN_MS;
      if (loud !== clipping) {
        clipping = loud;
        handlers.current.onClipping?.(loud);
      }
    }, abort.signal).catch((err: unknown) => {
      if (!abort.signal.aborted) {
        handlers.current.onError(errorText(err, "Nie udało się otworzyć mikrofonu."));
      }
    });
    return () => abort.abort();
  }, [transport]);

  return (
    <div
      ref={meter}
      role="meter"
      aria-label="Poziom sygnału mikrofonu"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={0}
      data-testid="mic-level-meter"
      className="relative h-2.5 overflow-hidden rounded-full bg-tint/10"
    >
      <span
        ref={bar}
        data-testid="mic-level-bar"
        className="absolute inset-0 origin-left bg-ok transition-transform duration-75 ease-out"
        style={{ transform: "scaleX(0)" }}
      />
      {/* Speech at a normal distance reaches this mark. */}
      <span aria-hidden="true" className="absolute inset-y-0 left-[35%] w-px bg-fg/50" />
    </div>
  );
}

interface MicrophoneCardProps {
  transport: AetherTransport;
  voiceStatus: VoiceStatusResponse;
  locked: boolean;
  onUpdate?: (payload: VoiceSettingsUpdatePayload) => Promise<void> | void;
}

export function MicrophoneCard({ transport, voiceStatus, locked, onUpdate }: MicrophoneCardProps) {
  const [devices, setDevices] = useState<InputDevice[] | null>(null);
  const [metering, setMetering] = useState(false);
  const [silent, setSilent] = useState(false);
  const [clipping, setClipping] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chosen = voiceStatus.settings.input_device ?? "";

  const refresh = useCallback(async () => {
    setError(null);
    try {
      setDevices((await transport.getInputDevices!()).devices);
    } catch (err) {
      setError(errorText(err, "Nie udało się odczytać listy mikrofonów."));
    }
  }, [transport]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const missing = chosen !== "" && devices !== null && !devices.some((device) => device.name === chosen);
  const problem =
    error ??
    (devices?.length === 0
      ? "Windows nie widzi żadnego mikrofonu. Podłącz go i kliknij „Odśwież”."
      : metering && silent
        ? "Mikrofon jest otwarty, ale nie daje sygnału. Sprawdź, czy nie jest wyciszony, i czy Windows pozwala go używać (Prywatność i zabezpieczenia → Mikrofon)."
        : voiceStatus.audio_input_reason);

  return (
    <Card
      testId="microphone-card"
      title="Mikrofon"
      description="Wybierz mikrofon i sprawdź, czy AETHER go słyszy. Miernik niczego nie nagrywa."
    >
      <Row label="Urządzenie" description="Domyślny mikrofon zmienia się razem z ustawieniami Windows.">
        <div className="flex flex-wrap items-center justify-end gap-2">
          <select
            aria-label="Wybór mikrofonu"
            data-testid="mic-device-select"
            value={chosen}
            disabled={locked}
            onChange={(e) => {
              setMetering(false);
              void onUpdate?.({ input_device: e.target.value });
            }}
            className={`${FIELD} max-w-[min(320px,40cqw)]`}
          >
            <option value="">Domyślny mikrofon Windows</option>
            {missing && <option value={chosen}>{chosen} (odłączony)</option>}
            {devices?.map((device) => (
              <option key={device.name} value={device.name}>
                {device.name}
              </option>
            ))}
          </select>
          <button type="button" data-testid="mic-refresh-btn" onClick={() => void refresh()} className={SECONDARY_BUTTON}>
            Odśwież
          </button>
        </div>
      </Row>
      <div className="space-y-3">
        <Row
          label="Poziom sygnału"
          description={
            metering
              ? "Mów normalnym głosem. Pasek powinien przekraczać kreskę."
              : "Otwiera mikrofon tylko na czas podglądu."
          }
        >
          <button
            type="button"
            data-testid="mic-meter-btn"
            aria-pressed={metering}
            onClick={() => {
              setError(null);
              setSilent(false);
              setClipping(false);
              setMetering(!metering);
            }}
            className={SECONDARY_BUTTON}
          >
            {metering ? "Zakończ podgląd" : "Pokaż poziom"}
          </button>
        </Row>
        {metering && (
          <LevelMeter
            transport={transport}
            onSilent={setSilent}
            onClipping={setClipping}
            onError={(message) => {
              setError(message);
              setMetering(false);
            }}
          />
        )}
        {metering && clipping && (
          <p role="status" data-testid="mic-clipping" className="text-danger-text">
            Sygnał jest przesterowany. Zmniejsz poziom mikrofonu w Windows albo odsuń się od niego.
          </p>
        )}
        {problem && (
          <p role="status" data-testid="mic-problem" className="text-warn-text">
            {problem}
          </p>
        )}
      </div>
    </Card>
  );
}
