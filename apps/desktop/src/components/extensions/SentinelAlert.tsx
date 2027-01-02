import { useEffect } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { getLanguage } from "../../services/i18n";
import type { SentinelDetection } from "../../types/system";
import { PRIMARY_BUTTON } from "../settings/ui";

const IDLE_MS = 3000;

/** Waits for alerts of the Room Sentinel extension; mounted only while the extension is on. */
export function SentinelWatch({
  transport,
  onAlert,
}: {
  transport: AetherTransport;
  onAlert: (alert: SentinelDetection | null) => void;
}) {
  useEffect(() => {
    let mounted = true;
    let timer: number | undefined;
    let shown = 0;
    const show = (alert: SentinelDetection | null) => {
      if ((alert?.id ?? 0) !== shown) {
        shown = alert?.id ?? 0;
        onAlert(alert);
      }
    };
    const wait = async () => {
      // While the watch is on, the backend answers only when something changes.
      const answer = await transport.waitForSentinelAlert!(shown).catch(() => null);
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

/** Fits in the area beside the floating Orb (246 x 180 px); the margin leaves the small buttons of the Orb free. */
export function SentinelAlertCard({ alert, onClose }: { alert: SentinelDetection; onClose: () => void }) {
  return (
    <section
      role="alert"
      data-testid="sentinel-alert"
      className="aether-tile-enter pointer-events-auto mx-4 w-52 space-y-1.5 rounded-2xl border border-edge-strong bg-solid p-2 text-xs text-fg"
    >
      {alert.jpeg && (
        <img
          src={`data:image/jpeg;base64,${alert.jpeg}`}
          alt="Osoba wykryta przez kamerę"
          className="h-28 w-full rounded-lg bg-canvas object-contain"
        />
      )}
      <div className="flex items-center gap-2 pl-1">
        <p className="min-w-0 flex-1">
          <span className="block truncate font-semibold">Wykryto osobę</span>
          <time dateTime={new Date(alert.at * 1000).toISOString()} className="text-[11px] tabular-nums text-muted">
            {new Date(alert.at * 1000).toLocaleTimeString(getLanguage())}
          </time>
        </p>
        <button type="button" aria-label="OK, zamknij alert" onClick={onClose} className={PRIMARY_BUTTON}>
          OK
        </button>
      </div>
    </section>
  );
}
