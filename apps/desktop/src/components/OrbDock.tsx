import { useEffect, useRef, useState, type ReactNode } from "react";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
import { useOrbClicks } from "../services/useOrbClicks";
import type { OrbPanelSide, OrbState, ReminderItem } from "../types/system";
import { AetherOrb, STATE_PALETTES, type OrbEyesOptions } from "./AetherOrb";
import { CloseIcon } from "./icons";
import { PillStack, type PillItem } from "./MicroPill";
import { MAX_ARC_SECONDS } from "./OrbRings";
import type { OrbConditions } from "./orbVisual";
import { useNearest } from "./OrbWidget";
import { QuickCommandBar, type QuickCommandBarProps } from "./QuickCommandBar";
import { runningName } from "./RemindersPanel";

const NO_TIMERS: ReminderItem[] = [];

/**
 * The Orb's own column beside the workspace. Its news leaves the Orb upwards, above the sign over its corner, and
 * stays inside the column. In a narrow window the same column slides over the workspace on demand.
 */
export function OrbDock({
  side,
  state,
  label,
  rings,
  eyes,
  conditions,
  errorMessage,
  offline,
  coinflip = false,
  pills,
  timers = NO_TIMERS,
  onCancelTimer,
  playing,
  bar,
  onOpenChat,
  onBoop,
  onBarToggle,
  onClose,
}: {
  side: OrbPanelSide;
  state: OrbState;
  label: string;
  rings: (size: string) => ReactNode;
  eyes: OrbEyesOptions;
  conditions?: OrbConditions;
  errorMessage?: string | null;
  offline?: boolean;
  coinflip?: boolean;
  pills: PillItem[];
  timers?: ReminderItem[];
  onCancelTimer: (id: string) => void;
  playing: ReactNode;
  bar: QuickCommandBarProps;
  /** Double click: the conversation with its command field. */
  onOpenChat: () => void;
  onBoop?: () => void;
  onBarToggle?: (open: boolean) => void;
  /** Given when the column covers the workspace and can be closed. */
  onClose?: () => void;
}) {
  const [barOpen, setBarOpen] = useState(false);
  const orbRef = useRef<HTMLButtonElement | null>(null);
  const barRef = useRef<HTMLDivElement | null>(null);
  const toggle = () =>
    setBarOpen((prev) => {
      const next = !prev;
      onBarToggle?.(next);
      return next;
    });
  const { click, expand } = useOrbClicks({
    onToggle: toggle,
    onExpand: () => {
      setBarOpen(false);
      onOpenChat();
    },
    onBoop,
  });
  useEscapeLayer(Boolean(onClose), ESC.menu, () => onClose?.());
  useEscapeLayer(barOpen, ESC.menu, () => {
    setBarOpen(false);
    orbRef.current?.focus();
  });
  useEffect(() => {
    if (!barOpen) {
      return;
    }
    const onPointerDown = (e: PointerEvent) => {
      const target = e.target as Node;
      // The Orb closes the bar by itself, once it knows that this is not a double click.
      if (!barRef.current?.contains(target) && !orbRef.current?.contains(target)) {
        setBarOpen(false);
      }
    };
    window.addEventListener("pointerdown", onPointerDown);
    return () => window.removeEventListener("pointerdown", onPointerDown);
  }, [barOpen]);

  const nearest = useNearest(timers);
  const palette = STATE_PALETTES[state];
  const counting = nearest && nearest.item.due_at - nearest.item.created_at <= MAX_ARC_SECONDS;
  const name = nearest ? runningName(nearest.item) : "";
  const items: PillItem[] = counting
    ? [
        ...pills,
        {
          id: `timer:${nearest.item.id}`,
          tone: "info",
          text: name,
          detail: nearest.left,
          actions: [{ label: "Anuluj", ariaLabel: `Anuluj odliczanie: ${name}`, run: () => onCancelTimer(nearest.item.id) }],
        },
      ]
    : pills;

  return (
    <>
      {onClose && (
        <div data-testid="orb-dock-scrim" aria-hidden="true" onClick={onClose} className="absolute inset-0 z-30 bg-canvas/60" />
      )}
      <aside
        aria-label="Panel Orba"
        data-testid="orb-dock"
        data-side={side}
        className={`flex flex-col items-center overflow-x-clip overflow-y-auto [scrollbar-width:none] ${
          onClose
            ? `absolute inset-y-0 z-40 w-[290px] max-w-[calc(100%-64px)] border-edge-strong bg-menu ${side === "left" ? "aether-slide-left left-0 border-r" : "aether-slide-right right-0 border-l"}`
            : "relative w-[clamp(264px,30vw,352px)] shrink-0"
        }`}
      >
        <div className="flex h-13 w-full shrink-0 items-center justify-center gap-2 px-10 text-[11px]">
          <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0 rounded-full" style={{ backgroundColor: palette.color }} />
          <p data-testid="orb-status-label" title={label} className={`truncate ${palette.text}`}>
            {label}
          </p>
          {onClose && (
            <button
              type="button"
              aria-label="Zamknij panel Orba"
              onClick={onClose}
              className="absolute top-3 right-3 rounded-full p-1.5 text-muted lit-tint/8 hover:text-fg"
            >
              <CloseIcon />
            </button>
          )}
        </div>

        <div className="my-auto flex w-full flex-col items-center gap-5 pt-20 pb-10">
          <div className="relative flex w-full justify-center">
            <AetherOrb
              {...conditions}
              state={state}
              label={label}
              errorMessage={errorMessage}
              offline={offline}
              rings={rings}
              eyes={eyes}
              coinflip={coinflip}
            >
              <button
                ref={orbRef}
                type="button"
                data-testid="dock-orb"
                aria-label="Orb AETHER: pasek poleceń"
                aria-expanded={barOpen}
                // A keyboard press has no second click to wait for.
                onClick={(e) => (e.detail === 0 ? toggle() : click(e.shiftKey))}
                onDoubleClick={(e) => !e.shiftKey && expand()}
                className="absolute inset-[4%] cursor-pointer rounded-full [--press:1]"
              />
            </AetherOrb>
            <div className={`pointer-events-none absolute inset-x-3 bottom-[calc(100%+2px)] z-20 flex ${side === "left" ? "justify-start" : "justify-end"}`}>
              <PillStack items={items} side={side} />
            </div>
          </div>
          {/* The place is kept, so the Orb never moves when the bar opens. */}
          <div className="relative flex min-h-[96px] w-full justify-center px-3">
            {barOpen ? (
              <div ref={barRef} data-testid="orb-dock-bar" className="absolute inset-x-3 top-0 z-30 [--slash-list:clamp(90px,calc(50vh-250px),13rem)]">
                <QuickCommandBar
                  {...bar}
                  onSubmit={(command) => {
                    setBarOpen(false);
                    bar.onSubmit(command);
                  }}
                  onCopyAnswer={
                    bar.onCopyAnswer &&
                    ((value) => {
                      setBarOpen(false);
                      bar.onCopyAnswer?.(value);
                    })
                  }
                  actions={bar.actions.map((action) => ({
                    ...action,
                    run: () => {
                      setBarOpen(false);
                      action.run();
                    },
                  }))}
                />
              </div>
            ) : (
              <div>{playing}</div>
            )}
          </div>
        </div>
      </aside>
    </>
  );
}
