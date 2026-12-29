import { useCallback, useEffect, useState } from "react";
import { Sparkline } from "../charts";
import { PRIMARY_BUTTON, StatusDot } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface NetStatus {
  interfaces: Array<{ name: string; ips: string[]; speed_mbps: number | null; virtual: boolean; active: boolean }>;
  online: boolean;
  summary: string;
}

interface Measurement {
  hosts: Array<{
    host: string;
    address: string | null;
    dns_ms: number | null;
    connect_ms: number | null;
    error: string | null;
    history: Array<number | null>;
  }>;
}

export function NetPulsePanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [status, setStatus] = useState<NetStatus | null>(null);
  const [measured, setMeasured] = useState<Measurement | null>(null);

  const load = useCallback(async () => setStatus(await run<NetStatus>("status")), [run]);
  useEffect(() => void load(), [load]);

  const measure = async () => {
    const next = await run<Measurement>("measure");
    if (next) {
      setMeasured(next);
    }
  };

  return (
    <div data-testid="net-pulse-panel" className="space-y-4">
      {status && (
        <>
          <p className="flex items-center gap-2 font-medium">
            <StatusDot health={status.online ? "ok" : "warn"} />
            {status.summary}
          </p>
          <ul className="space-y-1.5">
            {status.interfaces.map((item) => (
              <li key={item.name} className={`flex flex-wrap justify-between gap-x-4 ${item.active ? "" : "opacity-55"}`}>
                <span>
                  {item.name}
                  {item.virtual && <span className="text-[#F2F2F5]/50"> · wirtualny</span>}
                </span>
                <span className="text-[#F2F2F5]/70 tabular-nums select-text">
                  {item.ips.join(", ") || "bez adresu"}
                  {item.speed_mbps ? ` · ${item.speed_mbps} Mb/s` : ""}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      <button type="button" disabled={busy} onClick={() => void measure()} className={PRIMARY_BUTTON}>
        {busy ? "Mierzę…" : "Zmierz opóźnienie"}
      </button>
      {error && <Notice>{error}</Notice>}
      {measured && (
        <ul className="divide-y divide-white/6">
          {measured.hosts.map((item) => (
            <li key={item.host} className="flex flex-wrap items-center justify-between gap-3 py-2">
              <span className="min-w-0">
                <span className="font-medium">{item.host}</span>
                <span className="block text-[11px] text-[#F2F2F5]/55 tabular-nums">
                  {item.error ?? `DNS ${item.dns_ms ?? "–"} ms · połączenie ${item.connect_ms ?? "–"} ms`}
                </span>
              </span>
              <Sparkline values={item.history} label={`Czas połączenia z ${item.host}`} unit="ms" />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
