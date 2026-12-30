import { useEffect, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import { offerUndo } from "../services/undo";
import type { Routine, RoutineAction, RoutineInput, RoutineSchedule, RoutinesResponse } from "../types/system";
import { DANGER_BUTTON, FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON, ToggleRow } from "./settings/ui";

const DAYS = ["pn", "wt", "śr", "cz", "pt", "sb", "nd"];
const EMPTY: RoutineInput = {
  name: "Poranny brief",
  action: "daily_brief",
  schedule: { kind: "daily", time: "08:00", days: [] },
  speak: false,
};

export function describeSchedule(schedule: RoutineSchedule): string {
  if (schedule.kind === "interval") {
    return schedule.hours === 1 ? "co godzinę" : `co ${schedule.hours} godz.`;
  }
  return schedule.kind === "daily"
    ? `codziennie o ${schedule.time}`
    : `${schedule.days.map((day) => DAYS[day]).join(", ")} o ${schedule.time}`;
}

const when = (seconds: number) =>
  new Date(seconds * 1000).toLocaleString("pl-PL", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

/** Sections of a report: "**Timery:** …", one in a paragraph. */
function Report({ text }: { text: string }) {
  return text.split("\n\n").map((part) => {
    const section = /^\*\*(.+?):\*\* ([\s\S]*)$/.exec(part);
    return (
      <p key={part} className="leading-relaxed break-words select-text">
        {section ? <><span className="text-muted">{section[1]}:</span> {section[2]}</> : part}
      </p>
    );
  });
}

function Editor({
  draft,
  actions,
  busy,
  onChange,
  onSave,
  onCancel,
}: {
  draft: RoutineInput;
  actions: RoutinesResponse["actions"];
  busy: boolean;
  onChange: (draft: RoutineInput) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  const { schedule } = draft;
  const setKind = (kind: RoutineSchedule["kind"]) =>
    onChange({
      ...draft,
      schedule:
        kind === "interval"
          ? { kind, hours: 3 }
          : {
              kind,
              time: schedule.kind === "interval" ? "08:00" : schedule.time,
              days: kind === "weekly" ? [0, 1, 2, 3, 4] : [],
            },
    });
  const needed = actions.find((action) => action.id === draft.action && !action.ready)?.plugin;
  return (
    <form
      data-testid="routine-editor"
      className="space-y-3 rounded-lg bg-tint/4 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSave();
      }}
    >
      <div className="flex flex-wrap items-center gap-2">
        <input
          aria-label="Nazwa rutyny"
          required
          maxLength={60}
          value={draft.name}
          onChange={(e) => onChange({ ...draft, name: e.target.value })}
          className={`${FIELD} min-w-40 flex-1`}
        />
        <select
          aria-label="Co zrobić"
          value={draft.action}
          onChange={(e) => onChange({ ...draft, action: e.target.value as RoutineAction })}
          className={FIELD}
        >
          {actions.map((action) => (
            <option key={action.id} value={action.id}>
              {action.title}
            </option>
          ))}
        </select>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Kiedy"
          value={schedule.kind}
          onChange={(e) => setKind(e.target.value as RoutineSchedule["kind"])}
          className={FIELD}
        >
          <option value="daily">codziennie</option>
          <option value="weekly">w wybrane dni</option>
          <option value="interval">co kilka godzin</option>
        </select>
        {schedule.kind === "interval" ? (
          <label className="flex items-center gap-2">
            co
            <input
              type="number"
              aria-label="Co ile godzin"
              required
              min={1}
              max={168}
              value={schedule.hours || ""}
              onChange={(e) => onChange({ ...draft, schedule: { kind: "interval", hours: Number(e.target.value) } })}
              className={`${FIELD} w-20`}
            />
            godz.
          </label>
        ) : (
          <input
            type="time"
            aria-label="Godzina"
            required
            value={schedule.time}
            onChange={(e) => onChange({ ...draft, schedule: { ...schedule, time: e.target.value } })}
            className={FIELD}
          />
        )}
        {schedule.kind === "weekly" &&
          DAYS.map((day, index) => {
            const on = schedule.days.includes(index);
            return (
              <button
                key={day}
                type="button"
                aria-pressed={on}
                onClick={() =>
                  onChange({
                    ...draft,
                    schedule: { ...schedule, days: on ? schedule.days.filter((d) => d !== index) : [...schedule.days, index] },
                  })
                }
                className={`rounded-md px-2 py-1.5 ${on ? "bg-accent/30" : "bg-tint/6 text-muted"}`}
              >
                {day}
              </button>
            );
          })}
      </div>
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={draft.speak}
          onChange={(e) => onChange({ ...draft, speak: e.target.checked })}
          className="h-4 w-4 accent-accent"
        />
        Od razu przeczytaj na głos (nie podczas „Nie przeszkadzać”)
      </label>
      {needed && <p className="text-warn-text">To działanie wymaga włączonej wtyczki {needed}.</p>}
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
          Zapisz
        </button>
        <button type="button" onClick={onCancel} className={SECONDARY_BUTTON}>
          Anuluj
        </button>
      </div>
    </form>
  );
}

/** Routines and their latest results; the same panel is used in the palette and in the settings. */
export function RoutinesPanel({
  transport,
  openId,
  onSpeak,
}: {
  transport: AetherTransport;
  /** Show the latest result of this routine at once. */
  openId?: string;
  onSpeak?: (text: string) => void;
}) {
  const [data, setData] = useState<RoutinesResponse | null>(null);
  const [draft, setDraft] = useState<(RoutineInput & { id?: string }) | null>(null);
  const [shown, setShown] = useState<string | null>(openId ?? null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    transport.getRoutines!().then(
      (next) => !cancelled && setData(next),
      (err: unknown) => !cancelled && setError(errorText(err, "Nie udało się odczytać rutyn."))
    );
    return () => {
      cancelled = true;
    };
  }, [transport]);

  const change = async (id: string, request: () => Promise<RoutinesResponse>, done?: () => void) => {
    setBusy(id);
    setError(null);
    try {
      setData(await request());
      done?.();
    } catch (err) {
      setError(errorText(err, "Nie udało się zapisać zmiany."));
    } finally {
      setBusy(null);
    }
  };
  const save = () => {
    const { id, ...values } = draft!;
    void change("editor", () => transport.saveRoutine!(values, id), () => setDraft(null));
  };
  const edit = ({ id, name, action, schedule, speak }: Routine) => setDraft({ id, name, action, schedule, speak });

  return (
    <div data-testid="routines-panel" className="space-y-4 text-xs">
      {data?.routines.length === 0 && !draft && (
        <p className="text-muted">Nie masz jeszcze rutyn. Rutyna o wybranej porze przygotuje brief albo o czymś przypomni.</p>
      )}
      <ul className="space-y-2">
        {data?.routines.map((item) => {
          const result = shown === item.id ? item.last_result : null;
          return (
            <li key={item.id} data-testid="routine" className="space-y-3 rounded-lg bg-tint/4 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <div className="min-w-40 flex-1">
                  <p className={`font-medium break-words ${item.enabled ? "" : "text-muted"}`}>{item.name}</p>
                  <p className="mt-0.5 text-muted">
                    {data.actions.find((action) => action.id === item.action)?.title} · {describeSchedule(item.schedule)}
                    {item.enabled ? ` · następna: ${when(item.next_run_at)}` : " · wstrzymana"}
                  </p>
                </div>
                <button
                  type="button"
                  aria-label={`Uruchom teraz: ${item.name}`}
                  disabled={busy !== null}
                  onClick={() => void change(item.id, () => transport.routineAction!(item.id, "run-now"), () => setShown(item.id))}
                  className={SECONDARY_BUTTON}
                >
                  {busy === item.id ? "Chwila…" : "Uruchom teraz"}
                </button>
                <button
                  type="button"
                  aria-label={`${item.enabled ? "Pauza" : "Włącz"}: ${item.name}`}
                  disabled={busy !== null}
                  onClick={() => void change(item.id, () => transport.routineAction!(item.id, item.enabled ? "pause" : "resume"))}
                  className={SECONDARY_BUTTON}
                >
                  {item.enabled ? "Pauza" : "Włącz"}
                </button>
                <button type="button" aria-label={`Edytuj: ${item.name}`} onClick={() => edit(item)} className={SECONDARY_BUTTON}>
                  Edytuj
                </button>
                <button
                  type="button"
                  aria-label={`Usuń: ${item.name}`}
                  disabled={busy !== null}
                  onClick={() =>
                    void change(item.id, () => transport.deleteRoutine!(item.id), () => {
                      if (transport.restoreRoutine) {
                        offerUndo(`Usunięto rutynę: ${item.name}`, async () => setData(await transport.restoreRoutine!(item.id)));
                      }
                    })
                  }
                  className={DANGER_BUTTON}
                >
                  Usuń
                </button>
              </div>
              {result ? (
                <div data-testid="routine-result" className="space-y-2 border-t border-edge pt-3">
                  <p className="font-medium">
                    {result.title}
                    {item.last_run_at && <span className="font-normal text-muted"> · {when(item.last_run_at)}</span>}
                  </p>
                  {result.ok ? <Report text={result.content} /> : <p className="text-warn-text">{result.content}</p>}
                  <div className="flex gap-2">
                    {onSpeak && result.ok && (
                      <button type="button" onClick={() => onSpeak(result.spoken)} className={PRIMARY_BUTTON}>
                        Przeczytaj na głos
                      </button>
                    )}
                    <button type="button" onClick={() => setShown(null)} className={SECONDARY_BUTTON}>
                      Zwiń
                    </button>
                  </div>
                </div>
              ) : (
                item.last_result && (
                  <button type="button" onClick={() => setShown(item.id)} className="text-muted hover:text-fg">
                    Pokaż ostatni wynik
                  </button>
                )
              )}
            </li>
          );
        })}
      </ul>
      {data && draft && (
        <Editor
          draft={draft}
          actions={data.actions}
          busy={busy !== null}
          onChange={(next) => setDraft({ ...next, id: draft.id })}
          onSave={save}
          onCancel={() => setDraft(null)}
        />
      )}
      {data && !draft && (
        <button type="button" onClick={() => setDraft(EMPTY)} className={SECONDARY_BUTTON}>
          + Nowa rutyna
        </button>
      )}
      {data && (
        <ToggleRow
          label="Powitanie głosowe"
          description="Raz dziennie, po pierwszym otwarciu AETHER-a. Nigdy podczas „Nie przeszkadzać”."
          checked={data.greeting}
          disabled={busy !== null}
          onChange={(enabled) => void change("greeting", () => transport.setGreeting!(enabled))}
        />
      )}
      {error && (
        <p role="alert" className="text-danger-text">
          {error}
        </p>
      )}
    </div>
  );
}
