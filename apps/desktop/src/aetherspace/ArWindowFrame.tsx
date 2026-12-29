import { useRef, type PointerEvent, type ReactNode } from "react";
import { CloseIcon } from "../components/icons";
import { isHandEvent } from "./handPointer";
import type { ArWindowDefinition } from "./registry";
import type { ArStore, ArWindowState } from "./store";

interface DragOptions {
  onStart: () => void;
  onMove: (dx: number, dy: number) => void;
}

/** Pointer drag that works the same for the mouse and for a pinching hand. */
function useDrag({ onStart, onMove }: DragOptions) {
  const start = useRef<{ id: number; x: number; y: number } | null>(null);
  const finish = (e: PointerEvent) => {
    if (start.current?.id === e.pointerId) {
      start.current = null;
    }
  };
  return {
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      if (e.button !== 0 || start.current) {
        return;
      }
      start.current = { id: e.pointerId, x: e.clientX, y: e.clientY };
      if (!isHandEvent(e)) {
        e.currentTarget.setPointerCapture?.(e.pointerId);
      }
      onStart();
    },
    onPointerMove: (e: PointerEvent) => {
      if (start.current?.id === e.pointerId) {
        onMove(e.clientX - start.current.x, e.clientY - start.current.y);
      }
    },
    onPointerUp: finish,
    onPointerCancel: finish,
  };
}

interface ArWindowFrameProps {
  store: ArStore;
  definition: ArWindowDefinition;
  window: ArWindowState;
  active: boolean;
  children: ReactNode;
}

export function ArWindowFrame({ store, definition, window: win, active, children }: ArWindowFrameProps) {
  const origin = useRef(win);
  const remember = () => {
    origin.current = win;
  };
  const move = useDrag({
    onStart: remember,
    onMove: (dx, dy) => store.moveTo(win.id, origin.current.x + dx, origin.current.y + dy),
  });
  const resize = useDrag({
    onStart: remember,
    onMove: (dx, dy) =>
      store.resizeTo(win.id, origin.current.width + dx, origin.current.height + dy),
  });
  const Icon = definition.icon;

  return (
    <section
      role="dialog"
      aria-label={definition.title}
      data-ar-window={win.id}
      data-testid={`ar-window-${win.id}`}
      onPointerDownCapture={() => store.focus(win.id)}
      style={{ left: win.x, top: win.y, width: win.width, height: win.height, zIndex: win.z }}
      className={`${definition.seeThrough ? "bg-black/20" : "aether-ar-glass"} absolute flex flex-col overflow-hidden rounded-2xl border ${
        active ? "border-white/25" : "border-white/12"
      }`}
    >
      <header
        className={`flex shrink-0 items-stretch border-b border-white/8 ${
          definition.seeThrough ? "bg-[#0B0C10]/75" : ""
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
          aria-label={`Zamknij okno ${definition.title}`}
          onClick={() => store.close(win.id)}
          className="aether-ar-target flex w-12 items-center justify-center text-white/60 hover:bg-white/10 hover:text-white"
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
