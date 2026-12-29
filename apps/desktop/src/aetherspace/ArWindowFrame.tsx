import { useRef, type ReactNode } from "react";
import { CloseIcon, MinimizeIcon } from "../components/icons";
import { usePointerDrag } from "./pointerDrag";
import type { ArWindowDefinition } from "./registry";
import type { ArStore, ArWindowState } from "./store";

const HEADER_BUTTON =
  "aether-ar-target flex w-12 items-center justify-center text-white/60 hover:bg-white/10 hover:text-white";

interface ArWindowFrameProps {
  store: ArStore;
  definition: ArWindowDefinition;
  window: ArWindowState;
  active: boolean;
  /** Without a picture behind them, see-through windows only become hard to read. */
  cameraOn: boolean;
  children: ReactNode;
}

export function ArWindowFrame({ store, definition, window: win, active, cameraOn, children }: ArWindowFrameProps) {
  const origin = useRef(win);
  const remember = () => {
    origin.current = win;
  };
  const move = usePointerDrag({
    onStart: remember,
    onMove: (dx, dy) => store.dragTo(win.id, origin.current.x + dx, origin.current.y + dy),
    onEnd: (vx, vy) => store.fling(win.id, vx, vy),
  });
  const resize = usePointerDrag({
    onStart: remember,
    onMove: (dx, dy) =>
      store.resizeTo(win.id, origin.current.width + dx, origin.current.height + dy),
  });
  const Icon = definition.icon;
  const offset = store.scatterOffset(win);
  const seeThrough = definition.seeThrough && cameraOn;

  return (
    <section
      role="dialog"
      aria-label={definition.title}
      data-ar-window={win.id}
      data-testid={`ar-window-${win.id}`}
      onPointerDownCapture={(e) => {
        if (offset !== 0) {
          e.stopPropagation(); // the visible strip of a pushed-off window only brings all of them back
          store.setScattered(false);
          return;
        }
        store.grab(win.id);
      }}
      style={{
        left: win.x,
        top: win.y,
        width: win.width,
        height: win.height,
        zIndex: win.z,
        display: win.minimized ? "none" : undefined,
        transform: offset ? `translateX(${offset}px)` : undefined,
      }}
      className={`${seeThrough ? "bg-black/20" : "aether-ar-glass"} absolute flex flex-col overflow-hidden rounded-2xl border transition-transform duration-300 ease-out ${
        active ? "border-white/25" : "border-white/12"
      }`}
    >
      <header
        className={`flex shrink-0 items-stretch border-b border-white/8 ${
          seeThrough ? "bg-[#0B0C10]/75" : ""
        }`}
      >
        <div
          {...move}
          data-ar-handle="move"
          data-testid={`ar-move-${win.id}`}
          className="flex h-11 min-w-0 flex-1 cursor-grab touch-none items-center gap-2.5 px-4 text-[13px] font-medium select-none active:cursor-grabbing"
        >
          <span className={active ? "text-[#A98BF0]" : "text-white/55"}>
            <Icon />
          </span>
          <span className="truncate">{definition.title}</span>
        </div>
        <button
          type="button"
          aria-label={`Minimalizuj okno ${definition.title}`}
          onClick={() => store.minimize(win.id)}
          className={HEADER_BUTTON}
        >
          <MinimizeIcon />
        </button>
        <button
          type="button"
          aria-label={`Zamknij okno ${definition.title}`}
          onClick={() => store.close(win.id)}
          className={HEADER_BUTTON}
        >
          <CloseIcon />
        </button>
      </header>
      <div className="min-h-0 flex-1 overflow-auto p-4 [scrollbar-width:thin]">{children}</div>
      <div
        {...resize}
        aria-hidden="true"
        data-ar-handle="resize"
        data-testid={`ar-resize-${win.id}`}
        className="absolute right-0 bottom-0 h-9 w-9 cursor-nwse-resize touch-none"
      >
        <span className="absolute right-2 bottom-2 h-3 w-3 rounded-br-md border-r-2 border-b-2 border-white/40" />
      </div>
    </section>
  );
}
