import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { MachineLoad, OrbitalAudio, OrbitalWidget, OrbWidgetData, ReminderItem, TaskRecord, ToolRun } from "../../types/system";
import { MicIcon, MicOffIcon, NextIcon, PlayPauseIcon, PreviousIcon, SpeakerIcon } from "../icons";
import { phaseLabel, remainingLabel, runningName } from "../RemindersPanel";

const TELEMETRY_POLL_MS = 1500;
const MEDIA_POLL_MS = 2000;
/** The slider sends its last position, not every pixel on the way. */
const VOLUME_SEND_MS = 150;
const BUTTON = "shrink-0 rounded-full p-1.5 text-muted transition-opacity hover:text-fg disabled:opacity-40";

export interface OrbitalContextBarsProps {
  widget: OrbitalWidget;
  side: "left" | "right";
  closing: boolean;
  /** The work shown by the progress bar has ended. */
  finished?: boolean;
  transport?: AetherTransport;
  /** Running and paused countdowns. */
  timers: ReminderItem[];
  onPauseTimer?: (id: string, paused: boolean) => void;
  onCancelTimer?: (id: string) => void;
  /** A change that needs consent first (R1 without automatic consent). */
  onTask?: (task: TaskRecord) => void;
  /** Hover Lock. */
  onHold: (held: boolean) => void;
  onUse: () => void;
}

/** Only the scale moves, so the bar costs the GPU nothing. */
function Fill({ share, className = "" }: { share: number; className?: string }) {
  return (
    <span aria-hidden="true" className={`block h-1 w-full overflow-hidden rounded-full bg-tint/12 ${className}`}>
      <span
        data-testid="orbital-fill"
        className="aether-orbital-fill block h-full w-full origin-left rounded-full transition-transform duration-300 ease-out"
        style={{ transform: `scaleX(${Math.max(0, Math.min(1, share))})` }}
      />
    </span>
  );
}

function usePolled<T>(read: (() => Promise<T>) | undefined, everyMs: number) {
  const [data, setData] = useState<T | null>(null);
  const readRef = useRef(read);
  readRef.current = read;
  const load = useCallback(async () => {
    const next = await readRef.current?.().catch(() => null);
    if (next) {
      setData(next);
    }
  }, []);
  useEffect(() => {
    void load();
    const timer = everyMs > 0 ? window.setInterval(() => void load(), everyMs) : undefined;
    return () => window.clearInterval(timer);
  }, [everyMs, load]);
  return { data, load };
}

type Known = Extract<OrbitalWidget, { kind: "telemetry" }>;

function TelemetryBar({ widget, transport }: { widget: Known; transport?: AetherTransport }) {
  const { data } = usePolled<MachineLoad>(transport?.getOrbitalTelemetry, TELEMETRY_POLL_MS);
  const now = data ?? widget;
  const meters = [
    { label: "CPU", value: now.cpu_percent, unit: "%" },
    { label: "RAM", value: now.ram_percent, unit: "%" },
    { label: "GPU", value: now.gpu_temperature_c, unit: "°C" },
  ];
  return (
    <dl className="grid w-full grid-cols-3 gap-3 px-1.5">
      {meters.map(({ label, value, unit }) => (
        <div key={label} className="space-y-1">
          <div className="flex items-baseline justify-between text-[10px]">
            <dt className="text-muted">{label}</dt>
            <dd className="font-medium tabular-nums">{value === null || value === undefined ? "–" : `${Math.round(value)}${unit}`}</dd>
          </div>
          <Fill share={(value ?? 0) / 100} />
        </div>
      ))}
    </dl>
  );
}

type AudioWidget = Extract<OrbitalWidget, { kind: "audio" }>;

function AudioBar({
  widget,
  transport,
  act,
}: {
  widget: AudioWidget;
  transport?: AetherTransport;
  act: (run: () => Promise<ToolRun | unknown>) => Promise<void>;
}) {
  const { data, load } = usePolled<OrbitalAudio>(transport?.getOrbitalAudio, 0);
  const [volume, setVolume] = useState(widget.volume ?? 0);
  // Drawn empty first, so the bar visibly glides to the level.
  const [drawn, setDrawn] = useState(false);
  const [muted, setMuted] = useState(Boolean(widget.muted));
  const [microphone, setMicrophone] = useState<boolean | null>(null);
  const sending = useRef<number | undefined>(undefined);
  const target = widget.volume ?? (widget.program ? null : (data?.volume ?? null));
  const silent = widget.muted ?? (widget.program ? false : (data?.muted ?? false));
  useEffect(() => {
    if (target !== null) {
      setVolume(target);
    }
  }, [target]);
  useEffect(() => {
    const timer = window.setTimeout(() => setDrawn(true), 30);
    return () => window.clearTimeout(timer);
  }, []);
  useEffect(() => setMuted(silent), [silent]);
  useEffect(() => () => window.clearTimeout(sending.current), []);

  const program = widget.program ?? undefined;
  const slide = (next: number) => {
    setVolume(next);
    window.clearTimeout(sending.current);
    sending.current = window.setTimeout(() => void act(() => transport!.setOrbitalAudio!({ program, volume: next })), VOLUME_SEND_MS);
  };
  const micMuted = microphone ?? data?.microphone_muted ?? false;
  return (
    <div className="flex w-full items-center gap-1">
      <button
        type="button"
        aria-pressed={muted}
        aria-label={muted ? "Włącz dźwięk" : "Wycisz dźwięk"}
        onClick={() =>
          void act(async () => {
            const run = await transport!.setOrbitalAudio!({ program, muted: !muted });
            setMuted(!muted);
            return run;
          })
        }
        className={`${BUTTON} ${muted ? "bg-warn/20 text-warn-text" : ""}`}
      >
        <SpeakerIcon />
      </button>
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex items-baseline justify-between gap-2 text-[10px]">
          <span className="truncate text-muted">{widget.program ?? "Głośność systemu"}</span>
          <span className="font-medium tabular-nums">{muted ? "Wyciszono" : `${volume}%`}</span>
        </div>
        <div className="relative">
          <Fill share={drawn ? volume / 100 : 0} className={muted ? "opacity-40" : ""} />
          <input
            type="range"
            min={0}
            max={100}
            aria-label={`Głośność: ${widget.program ?? "system"}`}
            value={volume}
            onChange={(e) => slide(Number(e.target.value))}
            className="absolute -inset-y-2 left-0 h-5 w-full cursor-pointer opacity-0 focus-visible:opacity-60"
          />
        </div>
      </div>
      {transport?.toggleMicrophone && (
        <button
          type="button"
          aria-pressed={micMuted}
          aria-label={micMuted ? "Włącz mikrofon" : "Wycisz mikrofon"}
          onClick={() =>
            void act(async () => {
              setMicrophone((await transport.toggleMicrophone!()).muted);
              await load();
            })
          }
          className={`${BUTTON} ${micMuted ? "bg-warn/20 text-warn-text" : ""}`}
        >
          {micMuted ? <MicOffIcon /> : <MicIcon />}
        </button>
      )}
    </div>
  );
}

function TimerBar({ item, onPause, onCancel }: { item?: ReminderItem; onPause?: (paused: boolean) => void; onCancel?: () => void }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(timer);
  }, []);
  if (!item) {
    return <p className="px-1.5 text-[11px] text-muted">Brak aktywnego timera.</p>;
  }
  const paused = item.paused_left !== null && item.paused_left !== undefined;
  const left = paused ? item.paused_left! : Math.max(0, item.due_at - now);
  const total = item.total_seconds || Math.max(1, item.due_at - item.created_at);
  return (
    <div className="flex w-full items-center gap-1 pl-1.5">
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex items-baseline justify-between gap-2 text-[10px]">
          <span className="truncate text-muted">
            {runningName(item)}
            {item.cycle && ` · ${phaseLabel(item)}`}
          </span>
          <span className="font-medium tabular-nums">{remainingLabel(left)}</span>
        </div>
        <Fill share={1 - left / total} />
      </div>
      {onPause && item.kind !== "reminder" && (
        <button type="button" aria-label={paused ? "Wznów timer" : "Wstrzymaj timer"} onClick={() => onPause(!paused)} className={BUTTON}>
          <PlayPauseIcon playing={!paused} />
        </button>
      )}
      {onCancel && (
        <button type="button" aria-label="Anuluj timer" onClick={onCancel} className={BUTTON}>
          <span aria-hidden="true" className="block h-4 w-4 text-base leading-4">×</span>
        </button>
      )}
    </div>
  );
}

function MediaBar({ transport, act }: { transport?: AetherTransport; act: (run: () => Promise<unknown>) => Promise<void> }) {
  const { data, load } = usePolled<OrbWidgetData>(transport?.getOrbWidget, MEDIA_POLL_MS);
  const media = data?.media;
  const press = (action: "previous" | "play_pause" | "next") =>
    void act(async () => {
      await transport!.controlMedia!(action);
      await load();
    });
  return (
    <div className="flex w-full items-center gap-0.5 pl-1.5">
      <p className="min-w-0 flex-1 text-[11px] leading-tight">
        <span className="block truncate font-medium" data-no-i18n={media?.title ? "" : undefined}>
          {media?.title || "Nic nie gra"}
        </span>
        {media?.artist && (
          <span className="block truncate text-[10px] text-muted" data-no-i18n="">
            {media.artist}
          </span>
        )}
      </p>
      <button type="button" aria-label="Poprzedni" onClick={() => press("previous")} className={BUTTON}>
        <PreviousIcon />
      </button>
      <button type="button" aria-label="Odtwarzaj lub wstrzymaj" onClick={() => press("play_pause")} className={BUTTON}>
        <PlayPauseIcon playing={Boolean(media?.playing)} />
      </button>
      <button type="button" aria-label="Następny" onClick={() => press("next")} className={BUTTON}>
        <NextIcon />
      </button>
    </div>
  );
}

/** One slim bar beside the floating Orb. Which one, when and for how long is decided by `useOrbitalBar`. */
export function OrbitalContextBars({
  widget,
  side,
  closing,
  finished = false,
  transport,
  timers,
  onPauseTimer,
  onCancelTimer,
  onTask,
  onHold,
  onUse,
}: OrbitalContextBarsProps) {
  const [error, setError] = useState<string | null>(null);
  const act = useCallback(
    async (run: () => Promise<unknown>) => {
      onUse();
      setError(null);
      try {
        const task = ((await run()) as ToolRun | undefined)?.task;
        if (task) {
          onTask?.(task);
        }
      } catch (err) {
        setError(errorText(err, "Nie udało się wykonać tej akcji."));
      }
    },
    [onTask, onUse]
  );

  let content: ReactNode;
  if (widget.kind === "telemetry") {
    content = <TelemetryBar widget={widget} transport={transport} />;
  } else if (widget.kind === "audio") {
    content = <AudioBar widget={widget} transport={transport} act={act} />;
  } else if (widget.kind === "timer") {
    const id = widget.timer_id;
    content = (
      <TimerBar
        item={timers.find((item) => item.id === id)}
        onPause={onPauseTimer && ((paused) => (onUse(), onPauseTimer(id, paused)))}
        onCancel={onCancelTimer && (() => (onUse(), onCancelTimer(id)))}
      />
    );
  } else if (widget.kind === "media") {
    content = <MediaBar transport={transport} act={act} />;
  } else {
    content = (
      <div role="status" className="w-full space-y-1 px-1.5">
        <div className="flex items-baseline justify-between gap-2 text-[10px]">
          <span className="truncate">{finished ? "Zakończono" : widget.label}</span>
          <span className="text-muted tabular-nums">
            {widget.step}/{widget.total}
          </span>
        </div>
        <Fill share={finished ? 1 : (widget.step - 0.5) / widget.total} />
      </div>
    );
  }
  return (
    <section
      aria-label="Pasek kontekstowy Orba"
      data-testid="orbital-bar"
      data-kind={widget.kind}
      data-side={side}
      data-closing={closing}
      onPointerEnter={() => onHold(true)}
      onPointerLeave={() => onHold(false)}
      className={`aether-orbital-bar pointer-events-auto w-[236px] text-fg ${side === "right" ? "aether-slide-right" : "aether-slide-left"}`}
      style={
        closing
          ? { opacity: 0, transform: `translateX(${side === "right" ? -20 : 20}px) scale(0.96)`, transition: "transform 180ms ease-in, opacity 180ms ease-in" }
          : undefined
      }
    >
      <div className="flex min-h-11 items-center">{content}</div>
      {error && (
        <p role="alert" className="px-1.5 pb-1.5 text-[10px] text-danger-text">
          {error}
        </p>
      )}
    </section>
  );
}
