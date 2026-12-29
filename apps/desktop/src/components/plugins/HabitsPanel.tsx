import { useCallback, useEffect, useState } from "react";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface Habit {
  id: number;
  name: string;
  done_today: boolean;
  current_streak: number;
  longest_streak: number;
  total: number;
  days: string[];
}

interface Overview {
  habits: Habit[];
  /** Monday of the first week shown. */
  start: string;
  today: string;
  weeks: number;
}

const CELL = 12;
const STEP = 15;

function addDays(day: string, count: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + count);
  return date.toISOString().slice(0, 10);
}

function Heatmap({ habit, overview, onToggle }: { habit: Habit; overview: Overview; onToggle: (day: string, done: boolean) => void }) {
  const done = new Set(habit.days);
  const days = Array.from({ length: overview.weeks * 7 }, (_, index) => addDays(overview.start, index)).filter(
    (day) => day <= overview.today
  );
  return (
    <svg
      viewBox={`0 0 ${overview.weeks * STEP} ${7 * STEP}`}
      role="group"
      aria-label={`Kalendarz nawyku ${habit.name}, wykonany ${habit.days.length} razy w ${overview.weeks} tygodni`}
      className="block w-full max-w-sm"
    >
      {days.map((day, index) => (
        <rect
          key={day}
          x={Math.floor(index / 7) * STEP}
          y={(index % 7) * STEP}
          width={CELL}
          height={CELL}
          rx="3"
          data-done={done.has(day)}
          fill={done.has(day) ? "var(--color-accent)" : "rgba(255,255,255,0.08)"}
          stroke={day === overview.today ? "rgba(255,255,255,0.6)" : "none"}
          className="cursor-pointer"
          onClick={() => onToggle(day, !done.has(day))}
        >
          <title>
            {day}: {done.has(day) ? "wykonany" : "brak"}
          </title>
        </rect>
      ))}
    </svg>
  );
}

const plural = (count: number) => (count === 1 ? "1 dzień" : `${count} dni`);

export function HabitsPanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [name, setName] = useState("");
  const [hidden, setHidden] = useState<Habit | null>(null);

  const load = useCallback(async () => {
    const next = await run<Overview>("overview");
    if (next) {
      setOverview(next);
    }
  }, [run]);
  useEffect(() => void load(), [load]);

  const change = async (tool: string, args: Record<string, unknown>) => {
    const done = (await run(tool, args)) !== null;
    if (done) {
      await load();
    }
    return done;
  };

  return (
    <div data-testid="habits-panel" className="space-y-4">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void change("add", { name }).then((added) => added && setName(""));
        }}
      >
        <input
          aria-label="Nowy nawyk"
          required
          maxLength={60}
          placeholder="Nowy nawyk, np. Ruch 30 minut"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className={`${FIELD} min-w-0 flex-1`}
        />
        <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
          Dodaj
        </button>
      </form>
      {error && <Notice>{error}</Notice>}
      {hidden && (
        <p role="status" className="flex items-center gap-2 text-[#F2F2F5]/70">
          Ukryto „{hidden.name}”.
          <button
            type="button"
            onClick={() => void change("archive", { habit_id: hidden.id, restore: true }).then((done) => done && setHidden(null))}
            className={SECONDARY_BUTTON}
          >
            Cofnij
          </button>
        </p>
      )}
      {overview?.habits.length === 0 && <p className="text-[#F2F2F5]/60">Dodaj pierwszy nawyk, a potem odhaczaj go codziennie.</p>}
      <ul className="space-y-3">
        {overview?.habits.map((habit) => (
          <li key={habit.id} data-testid="habit-row" className="space-y-3 rounded-lg bg-white/4 p-3">
            <div className="flex flex-wrap items-center gap-3">
              <span className="min-w-0 flex-1">
                <span className="font-medium">{habit.name}</span>
                <span className="block text-[11px] text-[#F2F2F5]/55 tabular-nums">
                  passa {plural(habit.current_streak)} · najdłuższa {plural(habit.longest_streak)} · razem {habit.total}
                </span>
              </span>
              <button
                type="button"
                aria-label={`Ukryj nawyk: ${habit.name}`}
                disabled={busy}
                onClick={() => void change("archive", { habit_id: habit.id }).then((done) => done && setHidden(habit))}
                className="text-[11px] text-[#F2F2F5]/50 hover:text-white"
              >
                Ukryj
              </button>
              <button
                type="button"
                aria-pressed={habit.done_today}
                disabled={busy}
                onClick={() => void change("check", { habit_id: habit.id, done: !habit.done_today })}
                className={habit.done_today ? PRIMARY_BUTTON : SECONDARY_BUTTON}
              >
                {habit.done_today ? "✓ Zrobione dziś" : "Odhacz dziś"}
              </button>
            </div>
            <Heatmap
              habit={habit}
              overview={overview}
              onToggle={(day, done) => void change("check", { habit_id: habit.id, day, done })}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}
