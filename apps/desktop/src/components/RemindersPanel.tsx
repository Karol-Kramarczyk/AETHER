import { useEffect, useState } from "react";
import type { ReminderItem, RemindersResponse, SystemAlert } from "../types/system";
import type { PillItem } from "./MicroPill";

function clock(dueAt: number): string {
  return new Date(dueAt * 1000).toLocaleString("pl-PL", {
    ...(dueAt * 1000 - Date.now() > 20 * 3600 * 1000 ? { day: "2-digit", month: "2-digit" } : {}),
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function remainingLabel(seconds: number): string {
  const total = Math.max(0, Math.ceil(seconds));
  const hours = Math.floor(total / 3600);
  const pad = (n: number) => String(n).padStart(2, "0");
  const rest = `${pad(Math.floor((total % 3600) / 60))}:${pad(total % 60)}`;
  return hours > 0 ? `${hours}:${rest}` : rest;
}

const REMOVE_CLASS =
  "shrink-0 rounded-md bg-tint/8 px-2 py-1 text-[11px] transition hover:bg-tint/16";

/** A timer without a name carries the words said when it ends, which would be untrue while it runs. */
export const runningName = (item: ReminderItem) => (item.text === "Czas minął" ? "Timer" : item.text);

/** "Praca 2/4" or "Przerwa 2/4" of a running Pomodoro. */
export const phaseLabel = (item: ReminderItem) =>
  item.cycle ? `${item.cycle.phase === "work" ? "Praca" : "Przerwa"} ${item.cycle.round}/${item.cycle.rounds}` : null;

/** Compact list of running timers and reminders. */
export function RemindersPanel({
  reminders,
  onRemove,
  onPause,
}: {
  reminders: RemindersResponse | null;
  onRemove: (id: string) => void;
  /** `false` lets a paused countdown run on. */
  onPause?: (id: string, paused: boolean) => void;
}) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  const active = reminders?.active ?? [];
  const held = reminders?.paused ?? [];
  const ticking = active.length > 0;
  useEffect(() => {
    if (!ticking) {
      return;
    }
    setNow(Date.now() / 1000);
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(timer);
  }, [ticking]);

  return (
    <div data-testid="reminders-panel" className="space-y-2 text-xs">
      {active.length + held.length === 0 && (
        <p className="text-muted">
          Brak timerów. Powiedz lub napisz np. „ustaw timer na 10 minut” albo „przypomnij mi o 17:00
          o treningu”.
        </p>
      )}
      <ul className="space-y-1.5">
        {[...active, ...held].map((item) => {
          const paused = held.includes(item);
          return (
          <li key={item.id} className="flex items-center justify-between gap-3">
            <span className="min-w-0 truncate">
              {runningName(item)}
              {item.cycle && <span className="ml-1.5 text-muted">{phaseLabel(item)}</span>}
            </span>
            <span className={`ml-auto shrink-0 tabular-nums ${paused ? "text-muted" : "text-fg/70"}`}>
              {paused
                ? remainingLabel(item.paused_left ?? 0)
                : item.kind !== "reminder" || item.due_at - now < 3600
                  ? remainingLabel(item.due_at - now)
                  : clock(item.due_at)}
            </span>
            {onPause && item.kind !== "reminder" && (
              <button
                type="button"
                aria-label={`${paused ? "Wznów" : "Wstrzymaj"}: ${runningName(item)}`}
                onClick={() => onPause(item.id, !paused)}
                className={REMOVE_CLASS}
              >
                {paused ? "Wznów" : "Wstrzymaj"}
              </button>
            )}
            <button
              type="button"
              aria-label={`Anuluj: ${runningName(item)}`}
              onClick={() => onRemove(item.id)}
              className={REMOVE_CLASS}
            >
              Anuluj
            </button>
          </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Fired reminders, which stay until they are confirmed, and rare warnings of the system monitor. */
export function noticePills(
  due: ReminderItem[],
  alerts: SystemAlert[],
  onConfirm: (id: string) => void,
  onDismissAlert: (id: string) => void,
  onOpenRoutine: (id: string) => void
): PillItem[] {
  return [
    ...due.map((item) => ({
      id: `due:${item.id}`,
      tone: "info" as const,
      urgent: true,
      text:
        `${item.kind === "timer" ? "Koniec czasu" : item.kind === "pomodoro" ? "Koniec etapu" : "Przypomnienie"}: ${item.text}` +
        (item.late ? ` (termin minął o ${clock(item.due_at)})` : ""),
      actions: [{ label: "OK", ariaLabel: `Potwierdź: ${item.text}`, run: () => onConfirm(item.id) }],
    })),
    ...alerts.map((alert) => ({
      id: `alert:${alert.id}`,
      tone: alert.kind === "routine" ? ("info" as const) : ("warn" as const),
      text: alert.text,
      actions: alert.kind === "routine" ? [
        {
          label: "Otwórz",
          ariaLabel: `Otwórz: ${alert.text}`,
          run: () => {
            onDismissAlert(alert.id);
            onOpenRoutine(alert.id.replace(/^routine-/, ""));
          },
        },
        { label: "×", ariaLabel: `Zamknij: ${alert.text}`, run: () => onDismissAlert(alert.id) },
      ] : [{ label: "OK", ariaLabel: `Zamknij ostrzeżenie: ${alert.text}`, run: () => onDismissAlert(alert.id) }],
    })),
  ];
}
