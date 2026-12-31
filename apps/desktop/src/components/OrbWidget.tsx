import { useCallback, useEffect, useState, type ReactNode } from "react";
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

/** The nearest countdown and its remaining time, refreshed every second. */
export function useNearest(active: ReminderItem[]): { item: ReminderItem; left: string } | null {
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
  return next ? { item: next, left: remainingLabel(next.due_at - now) } : null;
}

const percent = (value: number | null | undefined) => (value === null || value === undefined ? "–" : `${Math.round(value)}%`);

/** One slim line under the sphere: what is heard now and a button that silences it. */
export function PlayingPill({
  text,
  buttonLabel,
  icon,
  onButton,
  onOpen,
  className = "",
}: {
  text: string;
  buttonLabel: string;
  icon: ReactNode;
  onButton: () => void;
  onOpen?: () => void;
  className?: string;
}) {
  return (
    <div
      data-testid="now-playing-pill"
      className={`aether-float pointer-events-auto flex h-7 items-center gap-0.5 rounded-full pr-3 pl-1 text-[11px] whitespace-nowrap text-fg/85 ${className}`}
    >
      <button type="button" aria-label={buttonLabel} title={buttonLabel} onClick={onButton} className="rounded-full p-1 text-muted hover:text-fg">
        {icon}
      </button>
      {onOpen ? (
        <button type="button" title={text} onClick={onOpen} className="min-w-0 truncate hover:text-fg">
          {text}
        </button>
      ) : (
        <span title={text} className="min-w-0 truncate">
          {text}
        </span>
      )}
    </div>
  );
}

/** The track of another program, shown only while it plays. */
export function NowPlayingPill({
  transport,
  onOpen,
  onPlaying,
  className,
}: {
  transport: AetherTransport;
  onOpen?: () => void;
  /** Tells the Orb what the pill knows; `false` also when the pill is taken away. */
  onPlaying?: (playing: boolean) => void;
  className?: string;
}) {
  const { data, load } = useWidget(transport, PILL_POLL_MS);
  const track = [data?.media.title, data?.media.artist].filter(Boolean).join(" — ");
  const playing = Boolean(data?.media.playing && track);
  useEffect(() => {
    onPlaying?.(playing);
    return () => onPlaying?.(false);
  }, [onPlaying, playing]);
  if (!playing) {
    return null;
  }
  return (
    <PlayingPill
      text={track}
      buttonLabel="Wstrzymaj odtwarzanie"
      icon={<PlayPauseIcon playing />}
      onButton={() => void transport.controlMedia?.("play_pause").then(load, () => undefined)}
      onOpen={onOpen}
      className={className}
    />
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
  const button = "rounded-lg p-2 lit-tint/10";
  return (
    <div data-testid="orb-widget-panel" className="space-y-3 text-xs">
      <dl className="grid grid-cols-2 gap-2">
        {(
          [
            ["Procesor", data?.cpu_percent],
            ["RAM", data?.ram_percent],
          ] as const
        ).map(([label, value]) => (
          <div key={label} className="rounded-lg bg-tint/5 px-3 py-2">
            <dt className="text-[11px] text-muted">{label}</dt>
            <dd className="font-medium tabular-nums">{percent(value)}</dd>
          </div>
        ))}
      </dl>
      <p className="flex justify-between gap-3">
        <span className="min-w-0 truncate">{nearest ? nearest.item.text : "Brak timera i skupienia"}</span>
        {nearest && <span className="shrink-0 font-medium tabular-nums">{nearest.left}</span>}
      </p>
      <div className="flex items-center gap-1 rounded-lg bg-tint/5 px-2 py-1">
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
          className={`rounded-lg px-2.5 py-1.5 ${data?.dnd.active ? "bg-accent/30 text-fg" : "bg-tint/6 text-fg/80"}`}
        >
          Nie przeszkadzać: {data?.dnd.active ? "wł." : "wył."}
        </button>
        {onHide && (
          <button type="button" onClick={onHide} className="text-[11px] text-muted hover:text-fg">
            Wyłącz widżet
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="text-danger-text">
          {error}
        </p>
      )}
    </div>
  );
}
