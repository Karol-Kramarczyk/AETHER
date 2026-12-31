import { useCallback, useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { HudData, MicrophoneState } from "../../types/system";
import { MicrophoneButton } from "../MicrophoneButton";
import { phaseLabel, remainingLabel, runningName } from "../RemindersPanel";

const POLL_MS = 2000;
export const HISTORY_SECONDS = 60;
const WIDTH = 300;
const HEIGHT = 96;
const TOP = 8;
const BASE = 80;

interface Sample {
  at: number;
  cpu: number | null;
  ram: number | null;
  gpu: number | null;
}

/** The last minute of one measure on a fixed scale 0–100, so the charts can be compared at a glance. */
function MinuteChart({ title, unit, samples, detail }: { title: string; unit: string; samples: Array<{ at: number; value: number | null }>; detail?: string }) {
  const [active, setActive] = useState<number | null>(null);
  const end = samples.at(-1)?.at ?? 0;
  const x = (at: number) => WIDTH * (1 - Math.min(HISTORY_SECONDS, end - at) / HISTORY_SECONDS);
  const y = (value: number) => BASE - (Math.max(0, Math.min(100, value)) / 100) * (BASE - TOP);
  let line = "";
  samples.forEach(({ at, value }, index) => {
    if (value !== null) {
      line += `${index === 0 || samples[index - 1].value === null ? "M" : "L"}${x(at).toFixed(1)} ${y(value).toFixed(1)}`;
    }
  });
  const shown = samples[active !== null && active < samples.length ? active : samples.length - 1];
  const text = (value: number | null | undefined) => (value === null || value === undefined ? "–" : `${Math.round(value)}${unit}`);
  return (
    <figure data-testid="hud-chart" className="aether-card space-y-2 bg-surface p-4">
      <figcaption className="flex items-baseline justify-between gap-2">
        <span className="text-xs text-muted">{title}</span>
        <span className="text-[11px] text-muted tabular-nums">{active !== null && shown ? `${Math.round(end - shown.at)} s temu` : detail}</span>
      </figcaption>
      <p className="text-2xl font-semibold tabular-nums">{text(shown?.value)}</p>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${title}: ostatnia minuta, teraz ${text(samples.at(-1)?.value)}`}
        className="block h-auto w-full"
        onPointerLeave={() => setActive(null)}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const at = ((e.clientX - box.left) / box.width) * WIDTH;
          let best = 0;
          samples.forEach((item, index) => {
            if (Math.abs(x(item.at) - at) < Math.abs(x(samples[best].at) - at)) {
              best = index;
            }
          });
          setActive(best);
        }}
      >
        {[0, 50, 100].map((level) => (
          <line key={level} x1="0" x2={WIDTH} y1={y(level)} y2={y(level)} stroke="var(--border)" />
        ))}
        <path data-testid="hud-line" d={line} fill="none" stroke="var(--color-accent-soft)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        {active !== null && shown && <line x1={x(shown.at)} x2={x(shown.at)} y1={TOP} y2={BASE} stroke="var(--border-strong)" />}
        {shown && shown.value !== null && (
          <circle cx={Math.min(WIDTH - 5, Math.max(5, x(shown.at)))} cy={y(shown.value)} r="4" fill="var(--color-accent-text)" stroke="var(--bg)" strokeWidth="2" />
        )}
        <text x="0" y={HEIGHT - 3} fontSize="10" fill="var(--text-muted)">
          60 s temu
        </text>
        <text x={WIDTH} y={HEIGHT - 3} textAnchor="end" fontSize="10" fill="var(--text-muted)">
          teraz
        </text>
      </svg>
    </figure>
  );
}

const Panel = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <section aria-label={title} className="aether-card bg-surface p-4">
    <h3 className="mb-3 text-xs text-muted">{title}</h3>
    {children}
  </section>
);

/** Live state of the computer. Nothing is measured for it once it is closed. */
export function HudView({ transport, onToggleMicrophone }: { transport: AetherTransport; onToggleMicrophone?: () => Promise<unknown> }) {
  const [data, setData] = useState<HudData | null>(null);
  const [history, setHistory] = useState<Sample[]>([]);
  const [microphone, setMicrophone] = useState<MicrophoneState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now() / 1000);
  const busy = useRef(false);

  const load = useCallback(async () => {
    if (document.hidden || busy.current || !transport.getHud) {
      return;
    }
    busy.current = true;
    try {
      const next = await transport.getHud();
      setData(next);
      setMicrophone(next.microphone);
      setNow(Date.now() / 1000);
      setError(null);
      setHistory((prev) => [
        ...prev.filter((item) => next.at - item.at <= HISTORY_SECONDS && item.at < next.at),
        { at: next.at, cpu: next.load.cpu_percent, ram: next.load.ram_percent, gpu: next.load.gpu_temperature_c },
      ]);
    } catch (err) {
      setError(errorText(err, "Nie udało się odczytać stanu komputera."));
    } finally {
      busy.current = false;
    }
  }, [transport]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  const series = (key: "cpu" | "ram" | "gpu") => history.map((item) => ({ at: item.at, value: item[key] }));
  const memory = data?.load.ram_used_gb != null && data.load.ram_total_gb != null ? `${data.load.ram_used_gb} / ${data.load.ram_total_gb} GB` : undefined;
  return (
    <div data-testid="hud-view" className="aether-panel-enter min-h-0 w-full flex-1 overflow-y-auto px-5 py-6 text-xs">
      <div className="mx-auto w-full max-w-5xl space-y-4">
        {error && (
          <p role="alert" className="rounded-lg bg-danger/12 px-3 py-2 text-danger-text">
            {error}
          </p>
        )}
        <div className="grid gap-4 md:grid-cols-3">
          <MinuteChart title="Procesor" unit="%" samples={series("cpu")} />
          <MinuteChart title="Pamięć RAM" unit="%" samples={series("ram")} detail={memory} />
          <MinuteChart title="Temperatura GPU" unit="°C" samples={series("gpu")} />
        </div>
        <table className="sr-only">
          <caption>Pomiary z ostatniej minuty</caption>
          <thead>
            <tr>
              <th>Czas</th>
              <th>Procesor</th>
              <th>Pamięć RAM</th>
              <th>Temperatura GPU</th>
            </tr>
          </thead>
          <tbody>
            {history.map((item) => (
              <tr key={item.at}>
                <th scope="row">{new Date(item.at * 1000).toLocaleTimeString("pl-PL")}</th>
                <td>{item.cpu ?? "–"}</td>
                <td>{item.ram ?? "–"}</td>
                <td>{item.gpu ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="grid gap-4 md:grid-cols-2">
          <Panel title="Najbardziej obciążające procesy">
            <table className="w-full tabular-nums">
              <thead className="text-left text-[11px] text-muted">
                <tr>
                  <th className="pb-1.5 font-normal">Program</th>
                  <th className="pb-1.5 text-right font-normal">Procesor</th>
                  <th className="pb-1.5 text-right font-normal">RAM</th>
                </tr>
              </thead>
              <tbody>
                {(data?.processes ?? []).map((item) => (
                  <tr key={item.pid} className="border-t border-edge">
                    <td className="max-w-0 truncate py-1.5" data-no-i18n="">
                      {item.name}
                    </td>
                    <td className="w-20 py-1.5 text-right">{item.cpu_percent}%</td>
                    <td className="w-20 py-1.5 text-right">{item.ram_mb} MB</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {data && data.processes.length === 0 && <p className="text-muted">Mierzę…</p>}
          </Panel>
          <div className="space-y-4">
            <Panel title="Mikrofon">
              {microphone ? (
                <div className="flex items-center justify-between gap-3">
                  <span className="min-w-0 truncate">
                    {microphone.muted ? "Wyciszony" : "Włączony"}
                    {microphone.device && <span className="ml-2 text-muted">{microphone.device}</span>}
                  </span>
                  {onToggleMicrophone && (
                    <MicrophoneButton
                      microphone={microphone}
                      onToggle={() => void onToggleMicrophone().then(load)}
                      className="shrink-0 rounded-full border border-edge p-2"
                    />
                  )}
                </div>
              ) : (
                <p className="text-muted">Brak danych.</p>
              )}
            </Panel>
            <Panel title="Porty deweloperskie">
              {data?.ports.length ? (
                <ul className="flex flex-wrap gap-2">
                  {data.ports.map((item) => (
                    <li key={`${item.port}:${item.pid}`} className="rounded-lg bg-tint/6 px-2.5 py-1.5" data-no-i18n="">
                      <span className="font-mono">{item.port}</span> <span className="text-muted">{item.process}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-muted">Żaden serwer deweloperski nie działa.</p>
              )}
            </Panel>
            <Panel title="Aktywne timery">
              {data?.timers.length ? (
                <ul className="space-y-1.5">
                  {data.timers.map((item) => (
                    <li key={item.id} className="flex justify-between gap-3">
                      <span className="min-w-0 truncate">
                        {runningName(item)}
                        {item.cycle && <span className="ml-2 text-muted">{phaseLabel(item)}</span>}
                      </span>
                      <span className="tabular-nums">{remainingLabel(item.paused_left ?? item.due_at - now)}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-muted">Brak timerów.</p>
              )}
            </Panel>
          </div>
        </div>
      </div>
    </div>
  );
}
