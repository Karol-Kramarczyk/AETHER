import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { WatcherConfig, WatchersResponse } from "../../types/system";
import { Card, FIELD, Row, SECONDARY_BUTTON, ToggleRow } from "./ui";

type NumberField = Exclude<keyof WatcherConfig, "resources" | "breaks">;

const LIMITS: Array<{ field: NumberField; label: string; min: number; max: number }> = [
  { field: "cpu_percent", label: "Procesor powyżej (%)", min: 50, max: 100 },
  { field: "cpu_seconds", label: "Procesor przez (s)", min: 10, max: 600 },
  { field: "ram_percent", label: "Pamięć powyżej (%)", min: 50, max: 99 },
  { field: "gpu_temperature_c", label: "Karta graficzna powyżej (°C)", min: 50, max: 100 },
  { field: "disk_free_gb", label: "Wolne na dysku C: poniżej (GB)", min: 1, max: 500 },
];

function NumberInput({ label, value, min, max, disabled, onSave }: { label: string; value: number; min: number; max: number; disabled: boolean; onSave: (next: number) => void }) {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  return (
    <input
      type="number"
      aria-label={label}
      min={min}
      max={max}
      value={text}
      disabled={disabled}
      onChange={(e) => setText(e.target.value)}
      onBlur={() => {
        const next = Math.round(Number(text));
        if (text && next >= min && next <= max) {
          if (next !== value) {
            onSave(next);
          }
        } else {
          setText(String(value));
        }
      }}
      className={`${FIELD} w-24`}
    />
  );
}

/** Local read-only watchers (R0). They stay silent during Do Not Disturb. */
export function WatchersCard({ transport }: { transport: AetherTransport }) {
  const [state, setState] = useState<WatchersResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    transport.getWatchers!()
      .then((next) => !cancelled && setState(next))
      .catch((err: unknown) => !cancelled && setError(errorText(err, "Nie udało się odczytać strażników.")));
    return () => {
      cancelled = true;
    };
  }, [transport]);

  const run = async (action: () => Promise<WatchersResponse>) => {
    setBusy(true);
    setError(null);
    try {
      setState(await action());
    } catch (err) {
      setError(errorText(err, "Nie udało się zapisać strażników."));
    } finally {
      setBusy(false);
    }
  };
  const config = state?.config;
  const save = (change: Partial<WatcherConfig>) => void run(() => transport.saveWatchers!({ ...config!, ...change }));

  return (
    <Card
      testId="watchers-card"
      title="Lokalne strażniki"
      description="Tylko odczytują stan komputera (R0). W trybie „Nie przeszkadzać” zostawiają cichy wpis w Powiadomieniach, bez głosu i bez dymków."
    >
      {config && (
        <ToggleRow
          label="Strażnik zasobów"
          description="Jeden meldunek, gdy przekroczony zostanie próg. Kolejny najwcześniej po 10 minutach."
          checked={config.resources}
          disabled={busy}
          testId="watcher-resources-toggle"
          onChange={(resources) => save({ resources })}
        />
      )}
      {config?.resources && (
        <div className="grid gap-3 @lg:grid-cols-2">
          {LIMITS.map(({ field, label, min, max }) => (
            <div key={field} className="flex items-center justify-between gap-3">
              <span>{label}</span>
              <NumberInput label={label} value={config[field]} min={min} max={max} disabled={busy} onSave={(next) => save({ [field]: next })} />
            </div>
          ))}
        </div>
      )}
      {config && (
        <ToggleRow
          label="Przerwy w pracy"
          description="Przypomina o przerwie po ustalonym czasie pracy przy komputerze."
          checked={config.breaks}
          disabled={busy}
          testId="watcher-breaks-toggle"
          onChange={(breaks) => save({ breaks })}
        />
      )}
      {config?.breaks && (
        <Row label="Przerwa co (min)">
          <NumberInput label="Przerwa co (min)" value={config.break_minutes} min={10} max={240} disabled={busy} onSave={(break_minutes) => save({ break_minutes })} />
        </Row>
      )}
      <div>
        <p className="font-medium">Obserwowane procesy</p>
        <p className="mt-0.5 leading-relaxed text-muted">Napisz np. „obserwuj proces blender i zamelduj po zakończeniu”.</p>
        {state?.processes.map((item) => (
          <div key={item.id} className="mt-2 flex items-center justify-between gap-3">
            <span className="font-mono">{item.name}</span>
            <button
              type="button"
              aria-label={`Przestań obserwować: ${item.name}`}
              disabled={busy}
              onClick={() => void run(() => transport.stopWatching!(item.id))}
              className={SECONDARY_BUTTON}
            >
              Przestań
            </button>
          </div>
        ))}
      </div>
      {error && <p role="alert" className="text-danger-text">{error}</p>}
    </Card>
  );
}
