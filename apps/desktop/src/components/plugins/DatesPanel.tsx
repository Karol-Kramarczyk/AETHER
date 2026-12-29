import { useEffect, useState, type ReactNode } from "react";
import { FIELD, PRIMARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

const ZONES = ["Europe/Warsaw", "UTC", "Europe/London", "America/New_York", "America/Los_Angeles", "Asia/Tokyo", "Asia/Kolkata", "Australia/Sydney"];

export interface Countdown {
  date: string;
  name: string;
  days: number;
}

/** Lines such as "2027-06-25 Wakacje"; days are counted between local midnights. */
export function countdowns(lines: string[], now = new Date()): Countdown[] {
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return lines
    .flatMap((line) => {
      const match = /^(\d{4}-\d{2}-\d{2})\s+(.+)$/.exec(line.trim());
      return match ? [{ date: match[1], name: match[2], days: Math.round((Date.parse(match[1]) - today) / 86_400_000) }] : [];
    })
    .sort((a, b) => Number(a.days < 0) - Number(b.days < 0) || a.days - b.days);
}

const when = (days: number) =>
  days === 0 ? "dziś" : days === 1 ? "jutro" : days > 0 ? `za ${days} dni` : days === -1 ? "wczoraj" : `${-days} dni temu`;

function Tool({
  props,
  tool,
  title,
  args,
  children,
}: {
  props: PluginPanelProps;
  tool: string;
  title: string;
  args: Record<string, unknown>;
  children: ReactNode;
}) {
  const { run, busy, error } = usePluginTool(props);
  const [result, setResult] = useState<{ summary: string; runs?: Array<{ time: string; day: string }> } | null>(null);
  return (
    <form
      aria-label={title}
      className="space-y-2 rounded-lg bg-white/4 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        void run<{ summary: string }>(tool, args).then(setResult);
      }}
    >
      <p className="font-medium">{title}</p>
      <div className="flex flex-wrap items-center gap-2">
        {children}
        <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
          Policz
        </button>
      </div>
      {error && <Notice>{error}</Notice>}
      {result && (
        <p role="status" className="select-text">
          {result.summary}
        </p>
      )}
      {result?.runs && (
        <ol className="list-decimal space-y-0.5 pl-6 text-[#F2F2F5]/75 tabular-nums">
          {result.runs.map((item) => (
            <li key={item.time}>
              {item.time.slice(0, 16).replace("T", " ")} · {item.day}
            </li>
          ))}
        </ol>
      )}
    </form>
  );
}

export function DatesPanel(props: PluginPanelProps) {
  const { transport, plugin } = props;
  const [events, setEvents] = useState<Countdown[] | null>(null);
  const [range, setRange] = useState({ start: "", end: "", polish_holidays: true });
  const [work, setWork] = useState({ start: "", count: "10" });
  const [zone, setZone] = useState({ time: "", from_zone: "Europe/Warsaw", to_zone: "UTC" });
  const [cron, setCron] = useState({ expression: "0 9 * * 1-5", zone_name: "Europe/Warsaw" });

  useEffect(() => {
    let cancelled = false;
    transport.getPluginConfig?.(plugin.id).then(
      (config) => {
        if (!cancelled) {
          setEvents(countdowns(Array.isArray(config.values.events) ? config.values.events.map(String) : []));
        }
      },
      () => undefined
    );
    return () => {
      cancelled = true;
    };
  }, [plugin.id, transport]);

  const date = (label: string, value: string, onChange: (value: string) => void) => (
    <input type="date" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={FIELD} />
  );
  const zoneSelect = (label: string, value: string, onChange: (value: string) => void) => (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={FIELD}>
      {ZONES.map((name) => (
        <option key={name}>{name}</option>
      ))}
    </select>
  );
  return (
    <div data-testid="dates-panel" className="space-y-3">
      {events && events.length > 0 ? (
        <ul aria-label="Odliczanie" className="grid gap-2 sm:grid-cols-3">
          {events.map((event) => (
            <li key={`${event.date}${event.name}`} className={`rounded-lg bg-white/6 p-3 ${event.days < 0 ? "opacity-55" : ""}`}>
              <p className="truncate text-[#F2F2F5]/70">{event.name}</p>
              <p className="text-base font-semibold tabular-nums">{when(event.days)}</p>
              <p className="text-[11px] text-[#F2F2F5]/50 tabular-nums">{event.date}</p>
            </li>
          ))}
        </ul>
      ) : (
        events && <p className="text-[#F2F2F5]/60">Wydarzenia do odliczania dodasz w ustawieniach tej wtyczki.</p>
      )}
      <Tool props={props} tool="difference" title="Dni między datami" args={{ ...range, start: range.start || "dziś", end: range.end || "dziś" }}>
        {date("Od", range.start, (start) => setRange({ ...range, start }))}
        <span aria-hidden="true">–</span>
        {date("Do", range.end, (end) => setRange({ ...range, end }))}
        <label className="flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={range.polish_holidays}
            onChange={(e) => setRange({ ...range, polish_holidays: e.target.checked })}
            className="h-4 w-4 accent-accent"
          />
          bez polskich świąt
        </label>
      </Tool>
      <Tool props={props} tool="add_workdays" title="Dodaj dni robocze" args={{ start: work.start || "dziś", count: Number(work.count) }}>
        {date("Początek", work.start, (start) => setWork({ ...work, start }))}
        <input
          type="number"
          aria-label="Liczba dni roboczych"
          required
          value={work.count}
          onChange={(e) => setWork({ ...work, count: e.target.value })}
          className={`${FIELD} w-24`}
        />
      </Tool>
      <Tool props={props} tool="convert_time" title="Strefy czasowe" args={{ ...zone, time: zone.time || "teraz" }}>
        <input
          aria-label="Godzina"
          placeholder="teraz, 14:30 albo 2027-01-05 14:30"
          value={zone.time}
          onChange={(e) => setZone({ ...zone, time: e.target.value })}
          className={`${FIELD} min-w-52`}
        />
        {zoneSelect("Ze strefy", zone.from_zone, (from_zone) => setZone({ ...zone, from_zone }))}
        <span aria-hidden="true">→</span>
        {zoneSelect("Do strefy", zone.to_zone, (to_zone) => setZone({ ...zone, to_zone }))}
      </Tool>
      <Tool props={props} tool="cron" title="Cron: 10 najbliższych uruchomień" args={cron}>
        <input
          aria-label="Wyrażenie cron"
          required
          spellCheck={false}
          value={cron.expression}
          onChange={(e) => setCron({ ...cron, expression: e.target.value })}
          className={`${FIELD} font-mono`}
        />
        {zoneSelect("Strefa", cron.zone_name, (zone_name) => setCron({ ...cron, zone_name }))}
      </Tool>
    </div>
  );
}
