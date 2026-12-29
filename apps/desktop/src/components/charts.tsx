import { useState } from "react";

const WIDTH = 560;
const HEIGHT = 120;
const TOP = 18;
const BASE = 98;

const dayLabel = (day: string) => `${day.slice(8, 10)}.${day.slice(5, 7)}`;

/** One measure over consecutive days. A single series, so it needs a title but no legend. */
export function DayBars({
  title,
  unit,
  days,
}: {
  title: string;
  unit: string;
  days: Array<{ day: string; value: number }>;
}) {
  const [active, setActive] = useState<number | null>(null);
  const total = days.reduce((sum, item) => sum + item.value, 0);
  const highest = Math.max(...days.map((item) => item.value), 0);
  const step = WIDTH / Math.max(1, days.length);
  const bar = Math.min(24, step - 6);
  const shown = active === null ? null : days[active];
  const count = (value: number) => value.toLocaleString("pl-PL");
  return (
    <figure className="space-y-1.5">
      <figcaption className="flex items-baseline justify-between gap-3">
        <span className="font-medium">{title}</span>
        <span role="status" className="text-[#F2F2F5]/60 tabular-nums">
          {shown ? `${dayLabel(shown.day)}: ${count(shown.value)} ${unit}` : `razem ${count(total)} ${unit}`}
        </span>
      </figcaption>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${title}: razem ${count(total)} ${unit} w ${days.length} dni`}
        className="block h-auto w-full"
        onPointerLeave={() => setActive(null)}
      >
        <line x1="0" x2={WIDTH} y1={BASE} y2={BASE} stroke="rgba(255,255,255,0.14)" />
        {days.map((item, index) => {
          const height = highest ? (item.value / highest) * (BASE - TOP) : 0;
          const x = index * step + (step - bar) / 2;
          const radius = Math.min(4, height);
          return (
            <g key={item.day} onPointerEnter={() => setActive(index)}>
              <rect x={index * step} y="0" width={step} height={HEIGHT} fill="transparent" />
              {item.value > 0 && (
                <path
                  data-testid="chart-bar"
                  d={`M${x} ${BASE}v${-(height - radius)}q0 ${-radius} ${radius} ${-radius}h${bar - 2 * radius}q${radius} 0 ${radius} ${radius}v${height - radius}Z`}
                  fill="var(--color-accent)"
                  opacity={active === null || active === index ? 1 : 0.5}
                />
              )}
              {item.value > 0 && item.value === highest && (
                <text x={x + bar / 2} y={BASE - height - 5} textAnchor="middle" fontSize="11" fill="rgba(242,242,245,0.75)">
                  {count(item.value)}
                </text>
              )}
              {(index % 3 === 0 || index === days.length - 1) && index !== days.length - 2 && (
                <text x={x + bar / 2} y={HEIGHT - 6} textAnchor="middle" fontSize="11" fill="rgba(242,242,245,0.5)">
                  {dayLabel(item.day)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <table className="sr-only">
        <caption>{title}</caption>
        <tbody>
          {days.map((item) => (
            <tr key={item.day}>
              <th scope="row">{item.day}</th>
              <td>
                {item.value} {unit}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

/** Ranking with the value written next to every bar. */
export function RankBars({ items }: { items: Array<{ name: string; value: number }> }) {
  const highest = Math.max(1, ...items.map((item) => item.value));
  return (
    <ul className="space-y-2">
      {items.map((item) => (
        <li key={item.name} className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)_3rem] items-center gap-3">
          <span className="truncate" title={item.name}>
            {item.name}
          </span>
          <svg viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true" className="h-2 w-full">
            <rect width={(item.value / highest) * 100} height="8" rx="1" fill="var(--color-accent)" />
          </svg>
          <span className="text-right text-[#F2F2F5]/70 tabular-nums">{item.value.toLocaleString("pl-PL")}</span>
        </li>
      ))}
    </ul>
  );
}

/** Recent measurements; `null` is a failed one and breaks the line. */
export function Sparkline({ values, label, unit }: { values: Array<number | null>; label: string; unit: string }) {
  const [active, setActive] = useState<number | null>(null);
  const known = values.filter((value): value is number => value !== null);
  const highest = Math.max(1, ...known);
  const x = (index: number) => (values.length < 2 ? 80 : 4 + (index / (values.length - 1)) * 152);
  const y = (value: number) => 30 - (value / highest) * 24;
  let path = "";
  values.forEach((value, index) => {
    if (value !== null) {
      path += `${index === 0 || values[index - 1] === null ? "M" : "L"}${x(index).toFixed(1)} ${y(value).toFixed(1)}`;
    }
  });
  const at = active ?? values.length - 1;
  const current = values[at];
  return (
    <span className="flex items-center gap-2">
      <svg
        viewBox="0 0 160 36"
        role="img"
        aria-label={`${label}: ${known.length} pomiarów, najwyżej ${highest} ${unit}`}
        className="h-9 w-40"
        onPointerLeave={() => setActive(null)}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const share = ((e.clientX - box.left) / box.width) * 160 - 4;
          setActive(Math.max(0, Math.min(values.length - 1, Math.round((share / 152) * (values.length - 1)))));
        }}
      >
        <line x1="0" x2="160" y1="31" y2="31" stroke="rgba(255,255,255,0.14)" />
        <path d={path} fill="none" stroke="var(--color-accent-soft)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        {current !== null && current !== undefined && (
          <circle cx={x(at)} cy={y(current)} r="4" fill="var(--color-accent-text)" stroke="#111217" strokeWidth="2" />
        )}
      </svg>
      <span className="w-16 text-[#F2F2F5]/70 tabular-nums">
        {current === null || current === undefined ? "brak" : `${current} ${unit}`}
      </span>
    </span>
  );
}
