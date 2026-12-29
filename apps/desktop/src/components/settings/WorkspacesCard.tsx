import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { TaskRecord, Workspace } from "../../types/system";
import { Card, DANGER_BUTTON, FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "./ui";

/** Saved window layouts: which programs were open and where. */
export function WorkspacesCard({
  transport,
  onTaskStarted,
}: {
  transport: AetherTransport;
  onTaskStarted: (task: TaskRecord) => void;
}) {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [name, setName] = useState("");
  const [volume, setVolume] = useState(true);
  const [preferences, setPreferences] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const attempt = async (action: () => Promise<void>, fallback: string) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorText(err, fallback));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    let cancelled = false;
    transport.getWorkspaces!().then(
      (next) => !cancelled && setWorkspaces(next),
      (err: unknown) => !cancelled && setError(errorText(err, "Nie udało się odczytać układów okien."))
    );
    return () => {
      cancelled = true;
    };
  }, [transport]);

  return (
    <Card
      testId="workspaces-card"
      title="Układy okien"
      description="Zapisuje, które dozwolone programy są teraz otwarte i gdzie stoją. Przywracanie uruchamia brakujące i ustawia okna; niczego nie zamyka i nie rusza okien wrażliwych (R4)."
    >
      <ul className="divide-y divide-white/6">
        {workspaces.map((item) => (
          <li key={item.id} data-testid="workspace-row" className="flex flex-wrap items-center gap-2 py-3">
            <div className="min-w-48 flex-1">
              <p className="font-medium">{item.name}</p>
              <p className="mt-0.5 text-[#F2F2F5]/55">
                {[
                  item.programs.join(", ") || "bez okien",
                  item.volume !== null && `głośność ${item.volume}%`,
                  item.preferences && "styl odpowiedzi i głos",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            </div>
            <button
              type="button"
              aria-label={`Przywróć: ${item.name}`}
              disabled={busy}
              onClick={() =>
                void attempt(
                  async () => onTaskStarted(await transport.runWorkspace!(item.id)),
                  "Nie udało się przywrócić układu."
                )
              }
              className={PRIMARY_BUTTON}
            >
              Przywróć
            </button>
            <button
              type="button"
              aria-label={`Zapisz obecny stan jako: ${item.name}`}
              title="Zastępuje zapisany układ obecnym ustawieniem okien"
              disabled={busy}
              onClick={() =>
                void attempt(
                  async () =>
                    setWorkspaces(
                      await transport.saveWorkspace!(
                        { name: item.name, volume: item.volume !== null, preferences: item.preferences !== null },
                        item.id
                      )
                    ),
                  "Nie udało się zapisać układu."
                )
              }
              className={SECONDARY_BUTTON}
            >
              Zaktualizuj
            </button>
            <button
              type="button"
              aria-label={`Usuń układ: ${item.name}`}
              disabled={busy}
              onClick={() =>
                void attempt(
                  async () => setWorkspaces(await transport.deleteWorkspace!(item.id)),
                  "Nie udało się usunąć układu."
                )
              }
              className={DANGER_BUTTON}
            >
              Usuń
            </button>
          </li>
        ))}
      </ul>
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          void attempt(async () => {
            setWorkspaces(await transport.saveWorkspace!({ name, volume, preferences }));
            setName("");
          }, "Nie udało się zapisać układu.");
        }}
      >
        <div className="flex gap-2">
          <input
            aria-label="Nazwa układu"
            required
            minLength={2}
            maxLength={60}
            value={name}
            placeholder="Nazwa, np. Kodowanie"
            onChange={(e) => setName(e.target.value)}
            className={`${FIELD} min-w-0 flex-1`}
          />
          <button type="submit" disabled={busy} className={SECONDARY_BUTTON}>
            Zapisz obecny układ
          </button>
        </div>
        <div className="flex flex-wrap gap-4 text-[#F2F2F5]/75">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={volume} onChange={(e) => setVolume(e.target.checked)} className="accent-[#7B3FE4]" />
            Zapamiętaj głośność
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={preferences}
              onChange={(e) => setPreferences(e.target.checked)}
              className="accent-[#7B3FE4]"
            />
            Zapamiętaj styl odpowiedzi i głos
          </label>
        </div>
      </form>
      {error && (
        <p role="alert" className="text-[#F4A6B0]">
          {error}
        </p>
      )}
    </Card>
  );
}
