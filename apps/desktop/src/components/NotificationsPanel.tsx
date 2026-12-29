import { useCallback, useEffect, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import type { DndStatus, NotificationKind, NotificationsResponse } from "../types/system";
import { ToggleRow } from "./settings/ui";

const KINDS: Array<{ id: NotificationKind | "all"; label: string }> = [
  { id: "all", label: "Wszystkie" },
  { id: "timer", label: "Timery" },
  { id: "system", label: "System" },
  { id: "security", label: "Bezpieczeństwo" },
  { id: "voice", label: "Głos" },
  { id: "focus", label: "Skupienie" },
];

const POLL_MS = 5000;
const LINK = "text-[11px] text-[#F2F2F5]/60 hover:text-white disabled:opacity-40";

/** Local notifications and Do Not Disturb. Nothing here leaves the computer. */
export function NotificationsPanel({
  transport,
  onChange,
}: {
  transport: AetherTransport;
  /** Lets the badge on the bell and muted bubbles follow at once. */
  onChange: (unread: number, dnd: DndStatus) => void;
}) {
  const [data, setData] = useState<NotificationsResponse | null>(null);
  const [filter, setFilter] = useState<NotificationKind | "all">("all");
  const [error, setError] = useState<string | null>(null);

  const apply = useCallback(
    async (request: Promise<NotificationsResponse>) => {
      try {
        const next = await request;
        setData(next);
        setError(null);
        onChange(next.unread, next.dnd);
      } catch (err) {
        setError(errorText(err, "Nie udało się odczytać powiadomień."));
      }
    },
    [onChange]
  );
  useEffect(() => {
    void apply(transport.getNotifications!());
    const timer = window.setInterval(() => void apply(transport.getNotifications!()), POLL_MS);
    return () => window.clearInterval(timer);
  }, [apply, transport]);

  const setDnd = async (enabled: boolean) => {
    try {
      const dnd = await transport.setDnd!(enabled);
      if (data) {
        setData({ ...data, dnd });
        onChange(data.unread, dnd);
      }
    } catch (err) {
      setError(errorText(err, "Nie udało się zmienić trybu."));
    }
  };

  const items = data?.items.filter((item) => filter === "all" || item.kind === filter) ?? [];
  return (
    <section aria-label="Powiadomienia" data-testid="notifications-panel" className="space-y-3 text-xs">
      <ToggleRow
        label="Nie przeszkadzać"
        description={
          data?.dnd.rule
            ? `Włączone przez regułę: ${data.dnd.rule}.`
            : "Wycisza dymki i automatyczne czytanie. Powiadomienia czekają tutaj."
        }
        checked={Boolean(data?.dnd.manual)}
        disabled={!data}
        testId="dnd-toggle"
        onChange={(next) => void setDnd(next)}
      />
      <div className="flex items-center gap-3 border-t border-white/8 pt-3">
        <select
          aria-label="Rodzaj powiadomień"
          value={filter}
          onChange={(e) => setFilter(e.target.value as NotificationKind | "all")}
          className="mr-auto rounded-md border border-white/12 bg-[#0B0C10] px-2 py-1 text-[11px]"
        >
          {KINDS.map((kind) => (
            <option key={kind.id} value={kind.id}>
              {kind.label}
            </option>
          ))}
        </select>
        <button type="button" disabled={!data?.unread} onClick={() => void apply(transport.readNotifications!())} className={LINK}>
          Oznacz jako przeczytane
        </button>
        <button type="button" disabled={!data?.items.length} onClick={() => void apply(transport.clearNotifications!())} className={LINK}>
          Wyczyść
        </button>
      </div>
      {error && (
        <p role="alert" className="text-[#F4A6B0]">
          {error}
        </p>
      )}
      {data && items.length === 0 && <p className="text-[#F2F2F5]/60">Brak powiadomień.</p>}
      <ul className="max-h-72 space-y-1 overflow-y-auto">
        {items.map((item) => (
          <li
            key={item.id}
            data-testid="notification"
            data-read={item.read}
            className={`flex gap-2.5 rounded-lg px-2.5 py-2 ${item.read ? "text-[#F2F2F5]/60" : "bg-white/5"}`}
          >
            <span
              aria-hidden="true"
              className={`mt-1 h-1.5 w-1.5 shrink-0 rounded-full ${item.read ? "bg-white/20" : "bg-accent-soft"}`}
            />
            <span className="min-w-0 flex-1 break-words select-text">{item.text}</span>
            <time className="shrink-0 text-[11px] text-[#F2F2F5]/45 tabular-nums">
              {new Date(item.created_at * 1000).toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" })}
            </time>
          </li>
        ))}
      </ul>
    </section>
  );
}
