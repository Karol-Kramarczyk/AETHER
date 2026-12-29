import { useEffect, useState } from "react";
import type { ReminderItem, RemindersResponse, SystemAlert } from "../types/system";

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
  "shrink-0 rounded-md bg-white/8 px-2 py-1 text-[11px] transition hover:bg-white/16";

/** Compact list of running timers and reminders. */
export function RemindersPanel({
  reminders,
  onRemove,
}: {
  reminders: RemindersResponse | null;
  onRemove: (id: string) => void;
}) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  const active = reminders?.active ?? [];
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
      {active.length === 0 && (
        <p className="text-[#F2F2F5]/60">
          Brak timerów. Powiedz lub napisz np. „ustaw timer na 10 minut” albo „przypomnij mi o 17:00
          o treningu”.
        </p>
      )}
      <ul className="space-y-1.5">
        {active.map((item) => (
          <li key={item.id} className="flex items-center justify-between gap-3">
            <span className="min-w-0 truncate">{item.text}</span>
            <span className="ml-auto shrink-0 text-[#F2F2F5]/70 tabular-nums">
              {item.kind === "timer" || item.due_at - now < 3600
                ? remainingLabel(item.due_at - now)
                : clock(item.due_at)}
            </span>
            <button
              type="button"
              aria-label={`Anuluj: ${item.text}`}
              onClick={() => onRemove(item.id)}
              className={REMOVE_CLASS}
            >
              Anuluj
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Rare warnings of the system monitor. */
export function SystemAlerts({
  alerts,
  onDismiss,
}: {
  alerts: SystemAlert[];
  onDismiss: (id: string) => void;
}) {
  return (
    <ul role="status" data-testid="system-alerts" className="space-y-1.5 text-xs">
      {alerts.map((alert) => (
        <li
          key={alert.id}
          className="flex items-center justify-between gap-3 rounded-lg bg-[#E5A93C]/12 px-3 py-2 text-[#F2C97D]"
        >
          <span className="min-w-0">{alert.text}</span>
          <button
            type="button"
            aria-label={`Zamknij ostrzeżenie: ${alert.text}`}
            onClick={() => onDismiss(alert.id)}
            className={`${REMOVE_CLASS} text-[#F2F2F5]`}
          >
            OK
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Fired reminders stay visible until the user confirms them. */
export function DueReminders({
  due,
  onDismiss,
}: {
  due: ReminderItem[];
  onDismiss: (id: string) => void;
}) {
  return (
    <ul role="alert" data-testid="due-reminders" className="space-y-1.5 text-xs">
      {due.map((item) => (
        <li
          key={item.id}
          className="flex items-center justify-between gap-3 rounded-lg bg-[#7B3FE4]/25 px-3 py-2"
        >
          <span className="min-w-0">
            <strong>{item.kind === "timer" ? "Koniec czasu" : "Przypomnienie"}</strong>
            {item.kind === "reminder" && `: ${item.text}`}
            {item.late && (
              <span className="text-[#F2F2F5]/60"> (termin minął o {clock(item.due_at)})</span>
            )}
          </span>
          <button
            type="button"
            aria-label={`Potwierdź: ${item.text}`}
            onClick={() => onDismiss(item.id)}
            className={REMOVE_CLASS}
          >
            OK
          </button>
        </li>
      ))}
    </ul>
  );
}
