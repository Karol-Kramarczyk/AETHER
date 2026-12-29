import { useEffect, useState } from "react";
import type { ArWindowProps } from "../registry";
import { timerView, useArState, type TimerMode } from "../store";
import { AR_BUTTON, AR_PRIMARY_BUTTON } from "./shared";

const MODES: Array<{ mode: TimerMode; label: string }> = [
  { mode: "focus", label: "Skupienie 25" },
  { mode: "break", label: "Przerwa 5" },
  { mode: "stopwatch", label: "Stoper" },
];

export function formatClock(ms: number, roundUp: boolean): string {
  const seconds = roundUp ? Math.ceil(ms / 1000) : Math.floor(ms / 1000);
  const two = (value: number) => String(value).padStart(2, "0");
  const hours = Math.floor(seconds / 3600);
  const rest = `${two(Math.floor(seconds / 60) % 60)}:${two(seconds % 60)}`;
  return hours > 0 ? `${hours}:${rest}` : rest;
}

export function TimerWindow({ store }: ArWindowProps) {
  const { timer } = useArState(store);
  const [now, setNow] = useState(() => Date.now());
  const running = timer.runningSince !== null;
  useEffect(() => {
    setNow(Date.now());
    if (!running) {
      return;
    }
    const id = window.setInterval(() => setNow(Date.now()), 200);
    return () => window.clearInterval(id);
  }, [running, timer]);
  const view = timerView(timer, Math.max(now, timer.runningSince ?? 0));

  return (
    <div className="flex h-full flex-col items-center justify-between gap-2 [container-type:size]">
      <div className="flex w-full gap-2">
        {MODES.map(({ mode, label }) => (
          <button
            key={mode}
            type="button"
            aria-pressed={timer.mode === mode}
            onClick={() => store.setTimerMode(mode)}
            className={`${AR_BUTTON} flex-1 px-2 whitespace-nowrap ${
              timer.mode === mode ? "border-[#7B3FE4] bg-[#7B3FE4]/30" : ""
            }`}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="w-full text-center">
        <p
          role="timer"
          data-testid="ar-timer-clock"
          style={{ fontSize: "clamp(40px, calc(100cqh - 156px), 84px)" }}
          className={`leading-none font-light tabular-nums ${
            view.finished ? "text-[#A98BF0]" : ""
          }`}
        >
          {formatClock(view.shownMs, timer.mode !== "stopwatch")}
        </p>
        {timer.mode !== "stopwatch" && (
          <div className="mx-auto mt-2 h-1 w-4/5 overflow-hidden rounded-full bg-white/12">
            <div className="h-full bg-[#7B3FE4]" style={{ width: `${view.progress * 100}%` }} />
          </div>
        )}
        <p role="status" className="mt-1 h-4 text-xs text-white/70">
          {view.finished ? "Czas minął" : ""}
        </p>
      </div>
      <div className="flex w-full gap-3">
        <button
          type="button"
          onClick={() => store.toggleTimer()}
          className={`${AR_PRIMARY_BUTTON} min-h-14 flex-1 text-base`}
        >
          {view.running ? "Pauza" : "Start"}
        </button>
        <button
          type="button"
          onClick={() => store.resetTimer()}
          className={`${AR_BUTTON} min-h-14 flex-1 text-base`}
        >
          Reset
        </button>
      </div>
    </div>
  );
}
