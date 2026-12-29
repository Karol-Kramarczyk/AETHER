import { useCallback, useEffect, useState } from "react";
import { remainingLabel } from "../RemindersPanel";
import { DANGER_BUTTON, FIELD, PRIMARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface FocusStats {
  active: { label: string; started_at: number; ends_at: number } | null;
  today_minutes: number;
  today_sessions: number;
  streak_days: number;
  week_minutes: number;
  week: Array<{ day: string; date: string; minutes: number }>;
  recent: Array<{ label: string; minutes: number; started: string; completed: boolean }>;
}

export function FocusPanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [stats, setStats] = useState<FocusStats | null>(null);
  const [minutes, setMinutes] = useState("");
  const [label, setLabel] = useState("");
  const [now, setNow] = useState(() => Date.now() / 1000);

  const load = useCallback(async () => {
    const next = await run<FocusStats>("stats");
    if (next) {
      setStats(next);
    }
  }, [run]);
  useEffect(() => void load(), [load]);

  const endsAt = stats?.active?.ends_at ?? null;
  useEffect(() => {
    if (endsAt === null) {
      return;
    }
    const timer = window.setInterval(() => {
      const next = Date.now() / 1000;
      setNow(next);
      if (next > endsAt + 1) {
        window.clearInterval(timer);
        void load();
      }
    }, 1000);
    setNow(Date.now() / 1000);
    return () => window.clearInterval(timer);
  }, [endsAt, load]);

  const change = async (tool: string, args: Record<string, unknown> = {}) => {
    if (await run(tool, args)) {
      await load();
    }
  };
  const longest = Math.max(1, ...(stats?.week.map((day) => day.minutes) ?? []));

  return (
    <div data-testid="focus-panel" className="space-y-4">
      {stats?.active ? (
        <div className="flex items-center gap-4 rounded-lg bg-white/4 p-4">
          <div className="min-w-0 flex-1">
            <p className="truncate font-medium">{stats.active.label || "Skupienie"}</p>
            <p className="text-2xl font-semibold tabular-nums">{remainingLabel(stats.active.ends_at - now)}</p>
          </div>
          <button type="button" disabled={busy} onClick={() => void change("stop")} className={DANGER_BUTTON}>
            Zakończ
          </button>
        </div>
      ) : (
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void change("start", { label, ...(minutes ? { minutes: Number(minutes) } : {}) });
          }}
        >
          <input
            aria-label="Nad czym pracujesz"
            placeholder="Nad czym pracujesz?"
            maxLength={80}
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            className={`${FIELD} min-w-40 flex-1`}
          />
          <input
            aria-label="Minuty"
            type="number"
            min={1}
            max={240}
            placeholder="min"
            title="Puste pole oznacza długość z ustawień wtyczki"
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
            className={`${FIELD} w-20`}
          />
          <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
            Zacznij skupienie
          </button>
        </form>
      )}
      {error && <Notice>{error}</Notice>}
      {stats && (
        <>
          <dl className="grid grid-cols-3 gap-2 text-center">
            {[
              ["Dziś", `${stats.today_minutes} min`],
              ["Ten tydzień", `${stats.week_minutes} min`],
              ["Passa", stats.streak_days === 1 ? "1 dzień" : `${stats.streak_days} dni`],
            ].map(([name, value]) => (
              <div key={name} className="rounded-lg bg-white/4 p-2">
                <dt className="text-[11px] text-[#F2F2F5]/55">{name}</dt>
                <dd className="mt-0.5 font-medium tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <ul aria-label="Minuty skupienia w tym tygodniu" className="flex h-28 items-end gap-2">
            {stats.week.map((day) => (
              <li key={day.date} className="flex h-full flex-1 flex-col items-center justify-end gap-1 text-[11px]">
                <span className="text-[#F2F2F5]/70 tabular-nums">{day.minutes || ""}</span>
                <span
                  aria-hidden="true"
                  className="w-full max-w-10 rounded-t bg-[#7B3FE4]"
                  style={{ height: `${Math.max(2, (day.minutes / longest) * 72)}px`, opacity: day.minutes ? 1 : 0.25 }}
                />
                <span className="text-[#F2F2F5]/55">{day.day}</span>
              </li>
            ))}
          </ul>
          {stats.recent.length > 0 && (
            <ul className="divide-y divide-white/6">
              {stats.recent.map((item) => (
                <li key={item.started} className="flex justify-between gap-3 py-1.5">
                  <span className="min-w-0 truncate">{item.label}</span>
                  <span className="shrink-0 text-[#F2F2F5]/55 tabular-nums">
                    {item.started.replace("T", " ")} · {item.minutes} min{!item.completed && " · przerwana"}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
