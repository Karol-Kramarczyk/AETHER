import { useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import type { DndStatus } from "../types/system";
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
  useEffect(() => {
    if (!open) {
      return;
    }
    const onPointerDown = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
      }
    };
    window.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        data-testid="notification-bell"
        aria-label={`Powiadomienia, nieprzeczytane: ${unread}${dnd?.active ? ", nie przeszkadzać włączone" : ""}`}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={`relative p-2 transition hover:text-white ${dnd?.active ? "text-accent-text" : "text-[#F2F2F5]/65"}`}
      >
        <BellIcon />
        {unread > 0 && (
          <span className="absolute top-0 right-0 min-w-4 rounded-full bg-accent px-1 text-center text-[10px] font-semibold text-on-accent tabular-nums">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute top-full right-0 z-40 mt-2 w-80 rounded-xl border border-white/12 bg-[#0C0D12] p-4 shadow-2xl">
          <NotificationsPanel transport={transport} onChange={onChange} />
        </div>
      )}
    </div>
  );
}
