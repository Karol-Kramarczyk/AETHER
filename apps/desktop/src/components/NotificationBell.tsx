import { useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import type { DndStatus } from "../types/system";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
import { BellIcon } from "./icons";
import { NotificationsPanel } from "./NotificationsPanel";

export function NotificationBell({
  transport,
  unread,
  dnd,
  onChange,
}: {
  transport: AetherTransport;
  unread: number;
  dnd: DndStatus | null;
  onChange: (unread: number, dnd: DndStatus) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement | null>(null);
  useEscapeLayer(open, ESC.menu, () => setOpen(false));
  useEffect(() => {
    if (!open) {
      return;
    }
    const onPointerDown = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener("pointerdown", onPointerDown);
    return () => window.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        data-testid="notification-bell"
        aria-label={`Powiadomienia, nieprzeczytane: ${unread}${dnd?.active ? ", nie przeszkadzać włączone" : ""}`}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={`relative rounded-full p-2 lit-tint/8 hover:text-fg ${dnd?.active ? "text-accent-text" : "text-muted"}`}
      >
        <BellIcon />
        {unread > 0 && (
          <span aria-hidden="true" data-testid="bell-dot" className="absolute top-1.5 right-1.5 h-1.5 w-1.5 rounded-full bg-accent" />
        )}
      </button>
      {open && (
        <div className="aether-tile-enter absolute top-full right-0 z-40 mt-2 w-80 max-w-[calc(100vw-16px)] rounded-xl border border-edge-strong bg-menu p-4">
          <NotificationsPanel transport={transport} onChange={onChange} />
        </div>
      )}
    </div>
  );
}
