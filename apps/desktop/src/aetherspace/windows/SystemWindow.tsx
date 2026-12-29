import { useEffect, useState } from "react";
import type { SystemMetrics } from "../../types/system";
import type { ArWindowProps } from "../registry";

const REFRESH_MS = 2000;

function Meter({ label, percent, detail }: { label: string; percent: number | null; detail?: string }) {
  return (
    <div>
      <p className="flex items-baseline justify-between text-[13px]">
        <span className="text-white/65">{label}</span>
        <span className="text-xl tabular-nums">
          {percent === null ? "brak pomiaru" : `${Math.round(percent)}%`}
        </span>
      </p>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-white/12">
        <div
          className="h-full rounded-full bg-[#7B3FE4] transition-[width] duration-500"
          style={{ width: `${percent ?? 0}%` }}
        />
      </div>
      {detail && <p className="mt-1 text-xs text-white/50 tabular-nums">{detail}</p>}
    </div>
  );
}

export function SystemWindow({ context }: ArWindowProps) {
  const [metrics, setMetrics] = useState<SystemMetrics | null>(null);
  const [failed, setFailed] = useState(false);
  const { transport } = context;

  useEffect(() => {
    let timer: number | undefined;
    let cancelled = false;
    const refresh = async () => {
      try {
        const next = await transport.getSystemMetrics?.();
        if (!cancelled) {
          setMetrics(next ?? null);
          setFailed(!next);
        }
      } catch {
        if (!cancelled) {
          setFailed(true);
        }
      }
      if (!cancelled) {
        timer = window.setTimeout(() => void refresh(), REFRESH_MS);
      }
    };
    void refresh();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [transport]);

  const rows: Array<[string, string, boolean]> = [
    ["Backend", context.backendOnline && !failed ? "Działa" : "Brak odpowiedzi", context.backendOnline && !failed],
    ["Model AI", context.geminiReady ? (context.model ?? "—") : "Gemini niegotowe", context.geminiReady],
    ["Mikrofon", context.microphoneOn ? "Włączony" : "Wyłączony", context.microphoneOn],
    ["Kamera", context.cameraOn ? "Włączona" : "Wyłączona", context.cameraOn],
  ];

  return (
    <div className="space-y-4">
      <Meter label="Procesor" percent={metrics?.cpu_percent ?? null} />
      <Meter
        label="Pamięć RAM"
        percent={metrics?.ram_percent ?? null}
        detail={
          metrics?.ram_used_gb != null && metrics.ram_total_gb != null
            ? `${metrics.ram_used_gb} z ${metrics.ram_total_gb} GB, backend AETHER: ${metrics.backend_ram_mb ?? "?"} MB`
            : undefined
        }
      />
      <dl className="space-y-2 text-[13px]">
        {rows.map(([label, value, on]) => (
          <div key={label} className="flex justify-between gap-3">
            <dt className="text-white/65">{label}</dt>
            <dd className="flex min-w-0 items-center gap-2">
              <span className="truncate">{value}</span>
              <span
                aria-hidden="true"
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${on ? "bg-[#7FE3C0]" : "bg-white/25"}`}
              />
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
