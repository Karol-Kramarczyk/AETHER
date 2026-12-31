import { useCallback, useEffect, useState } from "react";
import type { RemindersResponse } from "../types/system";
import type { AetherTransport } from "./apiClient";

const MAX_POLL_MS = 15_000;
/** Leaves the backend a moment to fire the timer before the UI asks about it. */
const AFTER_DUE_MS = 400;

/** Follows timers kept in the backend; `changeKey` marks moments when a command may have added one. */
export function useReminders(transport: AetherTransport, online: boolean, changeKey: string) {
  const [reminders, setReminders] = useState<RemindersResponse | null>(null);

  useEffect(() => {
    if (!online || !transport.getReminders) {
      return;
    }
    let cancelled = false;
    let timer: number | undefined;
    const load = async () => {
      const next = await transport.getReminders!().catch(() => null);
      if (cancelled) {
        return;
      }
      if (next) {
        setReminders(next);
      }
      const nearest = next?.active[0]?.due_at;
      const wait = nearest === undefined ? MAX_POLL_MS : nearest * 1000 - Date.now() + AFTER_DUE_MS;
      timer = window.setTimeout(() => void load(), Math.min(MAX_POLL_MS, Math.max(1000, wait)));
    };
    void load();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [changeKey, online, transport]);

  const removeReminder = useCallback(
    async (id: string) => {
      const next = await transport.removeReminder?.(id).catch(() => transport.getReminders?.() ?? null);
      if (next) {
        setReminders(next);
      }
    },
    [transport]
  );

  /** Stops a countdown and keeps the remaining time, or lets it run on. */
  const pauseReminder = useCallback(
    async (id: string, paused: boolean) => {
      const next = await (paused ? transport.pauseReminder?.(id) : transport.resumeReminder?.(id))?.catch(
        () => transport.getReminders?.() ?? null
      );
      if (next) {
        setReminders(next);
      }
    },
    [transport]
  );

  const dismissAlert = useCallback(
    async (id: string) => {
      const next = await transport.dismissAlert?.(id).catch(() => null);
      if (next) {
        setReminders(next);
      }
    },
    [transport]
  );

  return { reminders, removeReminder, pauseReminder, dismissAlert };
}
