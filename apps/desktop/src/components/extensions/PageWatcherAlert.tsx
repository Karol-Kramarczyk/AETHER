import { useEffect } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { getLanguage } from "../../services/i18n";
import type { PageWatcherAlert } from "../../types/system";
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";

const IDLE_MS = 3000;

/** Waits for Page Watcher stock/change alerts; mounted only while the extension is enabled. */
export function PageWatcherWatch({
  transport,
  onAlert,
}: {
  transport: AetherTransport;
  onAlert: (alert: PageWatcherAlert | null) => void;
}) {
  useEffect(() => {
    let mounted = true;
    let timer: number | undefined;
    let shown = 0;
    const show = (alert: PageWatcherAlert | null) => {
      if ((alert?.id ?? 0) !== shown) {
        shown = alert?.id ?? 0;
        onAlert(alert);
      }
    };
    const wait = async () => {
      const answer = await transport.waitForPageWatcherAlert!(shown).catch(() => null);
      if (!mounted) {
        return;
      }
      show(answer?.alert ?? null);
      timer = window.setTimeout(() => void wait(), answer?.watching ? 0 : IDLE_MS);
    };
    void wait();
    return () => {
      mounted = false;
      window.clearTimeout(timer);
      show(null);
    };
  }, [onAlert, transport]);
  return null;
}

/** Compact stock alert card beside the floating Orb (fits 246 px side area, Obsidian Matte safe). */
export function PageWatcherAlertCard({
  alert,
  onOpen,
  onClose,
}: {
  alert: PageWatcherAlert;
  onOpen: () => void;
  onClose: () => void;
}) {
  return (
    <section
      role="alert"
      data-testid="page-watcher-alert"
      className="aether-tile-enter pointer-events-auto mx-3 w-56 space-y-2 rounded-2xl border border-edge-strong bg-solid p-2.5 text-xs text-fg"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="rounded-full bg-ok/15 px-2 py-0.5 text-[10px] font-semibold text-ok-text">
          Dostępny!
        </span>
        <time dateTime={new Date(alert.at * 1000).toISOString()} className="text-[10px] tabular-nums text-muted">
          {new Date(alert.at * 1000).toLocaleTimeString(getLanguage())}
        </time>
      </div>
      <div className="min-w-0 space-y-0.5">
        <p data-testid="page-watcher-alert-title" className="line-clamp-2 font-semibold leading-snug break-words text-fg">
          {alert.title}
        </p>
        {(alert.variant || alert.price) && (
          <p data-testid="page-watcher-alert-meta" className="truncate text-[11px] tabular-nums text-muted">
            {[alert.variant, alert.price].filter(Boolean).join(" · ")}
          </p>
        )}
      </div>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          data-testid="page-watcher-open-btn"
          onClick={onOpen}
          className={`${PRIMARY_BUTTON} flex-1 px-2 py-1 text-[11px]`}
        >
          Otwórz stronę
        </button>
        <button
          type="button"
          data-testid="page-watcher-close-btn"
          aria-label="Zamknij alert"
          onClick={onClose}
          className={`${SECONDARY_BUTTON} px-2 py-1 text-[11px]`}
        >
          Zamknij
        </button>
      </div>
    </section>
  );
}
