import { useCallback, useEffect, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import type { DndStatus, MediaAction, OrbWidgetData, ReminderItem } from "../types/system";
import { NextIcon, PlayPauseIcon, PreviousIcon } from "./icons";
import { remainingLabel } from "./RemindersPanel";

const PILL_POLL_MS = 4000;
const PANEL_POLL_MS = 2000;

function useWidget(transport: AetherTransport, pollMs: number) {
  const [data, setData] = useState<OrbWidgetData | null>(null);
  const load = useCallback(async () => {
    if (!document.hidden) {
      const next = await transport.getOrbWidget!().catch(() => null);
      if (next) {
        setData(next);
      }
    }
  }, [transport]);
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), pollMs);
    return () => window.clearInterval(timer);
  }, [load, pollMs]);
  return { data, load };
}

/** Text of the nearest countdown, refreshed every second. */
function useNearest(active: ReminderItem[]): { text: string; left: string } | null {
  const [now, setNow] = useState(() => Date.now() / 1000);
  const next = [...active].sort((a, b) => a.due_at - b.due_at)[0];
  useEffect(() => {
    if (!next) {
      return;
    }
    setNow(Date.now() / 1000);
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(timer);
  }, [next]);
  return next ? { text: next.text, left: remainingLabel(next.due_at - now) } : null;
}

const percent = (value: number | null | undefined) => (value === null || value === undefined ? "–" : `${Math.round(value)}%`);

/** Collapsed form: one line under the sphere. */
export function OrbWidgetPill({
  transport,
  reminders,
  onOpen,
}: {
  transport: AetherTransport;
  reminders: ReminderItem[];
  onOpen: () => void;
}) {
  const { data } = useWidget(transport, PILL_POLL_MS);
  const nearest = useNearest(reminders);
  return (
    <button
      type="button"
      data-testid="orb-widget-pill"
      aria-label="Rozwiń widżet statusu"
      onClick={onOpen}
      className="pointer-events-auto absolute bottom-1 left-1/2 max-w-[172px] -translate-x-1/2 truncate rounded-full border border-white/12 bg-[#0C0D12]/90 px-2.5 py-0.5 text-[10px] whitespace-nowrap text-[#F2F2F5]/80 tabular-nums hover:text-white"
    >
      {nearest ? `${nearest.left} · ` : ""}CPU {percent(data?.cpu_percent)} · RAM {percent(data?.ram_percent)}
    </button>
  );
}

export function OrbWidgetPanel({
  transport,
  reminders,
  onDnd,
  onHide,
}: {
  transport: AetherTransport;
  reminders: ReminderItem[];
  onDnd: (dnd: DndStatus) => void;
  onHide?: () => void;
}) {
  const { data, load } = useWidget(transport, PANEL_POLL_MS);
  const nearest = useNearest(reminders);
  const [error, setError] = useState<string | null>(null);

  const act = async (action: () => Promise<unknown>) => {
    setError(null);
    try {
      await action();
      await load();
    } catch (err) {
      setError(errorText(err, "Nie udało się wykonać tej akcji."));
    }
  };
  const media = (action: MediaAction) => void act(() => transport.controlMedia!(action));
  const track = [data?.media.title, data?.media.artist].filter(Boolean).join(" — ");
  const button = "rounded-lg p-2 hover:bg-white/10";
  return (
    <div data-testid="orb-widget-panel" className="space-y-3 text-xs">
      <dl className="grid grid-cols-2 gap-2">
        {(
          [
            ["Procesor", data?.cpu_percent],
            ["RAM", data?.ram_percent],
          ] as const
        ).map(([label, value]) => (
          <div key={label} className="rounded-lg bg-white/5 px-3 py-2">
            <dt className="text-[11px] text-[#F2F2F5]/55">{label}</dt>
            <dd className="font-medium tabular-nums">{percent(value)}</dd>
          </div>
        ))}
      </dl>
      <p className="flex justify-between gap-3">
        <span className="min-w-0 truncate">{nearest ? nearest.text : "Brak timera i skupienia"}</span>
        {nearest && <span className="shrink-0 font-medium tabular-nums">{nearest.left}</span>}
      </p>
      <div className="flex items-center gap-1 rounded-lg bg-white/5 px-2 py-1">
        <span data-testid="now-playing" title={track} className="min-w-0 flex-1 truncate px-1">
          {track || (data?.media.available ? "Nic nie gra" : "Klawisze multimediów")}
        </span>
        <button type="button" aria-label="Poprzedni" onClick={() => media("previous")} className={button}>
          <PreviousIcon />
        </button>
        <button type="button" aria-label="Odtwarzaj lub wstrzymaj" onClick={() => media("play_pause")} className={button}>
          <PlayPauseIcon playing={Boolean(data?.media.playing)} />
        </button>
        <button type="button" aria-label="Następny" onClick={() => media("next")} className={button}>
          <NextIcon />
        </button>
      </div>
      <div className="flex items-center justify-between">
        <button
          type="button"
          aria-pressed={Boolean(data?.dnd.manual)}
          onClick={() => void act(async () => onDnd(await transport.setDnd!(!data?.dnd.manual)))}
          className={`rounded-lg px-2.5 py-1.5 ${data?.dnd.active ? "bg-accent/30 text-white" : "bg-white/6 text-[#F2F2F5]/80"}`}
        >
          Nie przeszkadzać: {data?.dnd.active ? "wł." : "wył."}
        </button>
        {onHide && (
          <button type="button" onClick={onHide} className="text-[11px] text-[#F2F2F5]/55 hover:text-white">
            Wyłącz widżet
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="text-[#F4A6B0]">
          {error}
        </p>
      )}
    </div>
  );
}
