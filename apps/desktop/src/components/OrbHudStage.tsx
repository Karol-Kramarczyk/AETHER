import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { HudSlot } from "../types/system";

const HUD_SLOTS: readonly HudSlot[] = ["top-left", "top-right", "bottom-left", "bottom-right"];

interface ConnectorCoords {
  width: number;
  height: number;
  x1: number;
  y1: number;
  midX: number;
  x2: number;
  y2: number;
}

interface OrbHudStageProps {
  orb: ReactNode;
  taskTile: ReactNode | null;
  taskId: string | null;
  initialSlot?: HudSlot;
}

function pickNextSlot(previous: HudSlot | null): HudSlot {
  const candidates = previous ? HUD_SLOTS.filter((s) => s !== previous) : HUD_SLOTS;
  const idx = Math.floor(Math.random() * candidates.length);
  return candidates[idx] ?? "top-right";
}

function fallbackCoordsForSlot(slot: HudSlot): ConnectorCoords {
  switch (slot) {
    case "top-left":
      return { width: 960, height: 340, x1: 420, y1: 155, midX: 370, x2: 310, y2: 110 };
    case "bottom-left":
      return { width: 960, height: 340, x1: 420, y1: 185, midX: 370, x2: 310, y2: 230 };
    case "bottom-right":
      return { width: 960, height: 340, x1: 540, y1: 185, midX: 590, x2: 650, y2: 230 };
    case "top-right":
    default:
      return { width: 960, height: 340, x1: 540, y1: 155, midX: 590, x2: 650, y2: 110 };
  }
}

export function OrbHudStage({ orb, taskTile, taskId, initialSlot }: OrbHudStageProps) {
  const [slot, setSlot] = useState<HudSlot>(initialSlot ?? "top-right");
  const lastTaskIdRef = useRef<string | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const orbRef = useRef<HTMLDivElement | null>(null);
  const tileRef = useRef<HTMLDivElement | null>(null);
  const [coords, setCoords] = useState<ConnectorCoords>(() =>
    fallbackCoordsForSlot(initialSlot ?? "top-right")
  );

  // Pick a fresh HUD slot whenever a new task starts, keeping it stable during polling updates.
  useEffect(() => {
    if (!taskId) {
      lastTaskIdRef.current = null;
      return;
    }
    if (lastTaskIdRef.current !== taskId) {
      lastTaskIdRef.current = taskId;
      if (initialSlot) {
        setSlot(initialSlot);
      } else {
        setSlot((prev) => pickNextSlot(prev));
      }
    }
  }, [taskId, initialSlot]);

  useLayoutEffect(() => {
    if (!taskTile) {
      return;
    }

    const computeConnector = () => {
      const stageEl = stageRef.current;
      const orbEl = orbRef.current;
      const tileEl = tileRef.current;
      if (!stageEl || !orbEl || !tileEl) {
        setCoords(fallbackCoordsForSlot(slot));
        return;
      }

      const stageRect = stageEl.getBoundingClientRect();
      const orbRect = orbEl.getBoundingClientRect();
      const tileRect = tileEl.getBoundingClientRect();

      if (stageRect.width < 10 || orbRect.width < 10 || tileRect.width < 10) {
        setCoords(fallbackCoordsForSlot(slot));
        return;
      }

      const orbCenterX = orbRect.left - stageRect.left + orbRect.width / 2;
      const orbCenterY = orbRect.top - stageRect.top + orbRect.height / 2;
      const tileCenterX = tileRect.left - stageRect.left + tileRect.width / 2;
      const tileCenterY = tileRect.top - stageRect.top + tileRect.height / 2;

      const isSideBySide = Math.abs(tileCenterX - orbCenterX) > orbRect.width * 0.65;
      if (isSideBySide) {
        const isLeft = tileCenterX < orbCenterX;
        const x1 = isLeft
          ? orbRect.left - stageRect.left + 8
          : orbRect.right - stageRect.left - 8;
        const y1 = orbCenterY;
        const x2 = isLeft
          ? tileRect.right - stageRect.left
          : tileRect.left - stageRect.left;
        const y2 = tileCenterY;
        const midX = x1 + (x2 - x1) * 0.45;
        setCoords({
          width: stageRect.width,
          height: stageRect.height,
          x1,
          y1,
          midX,
          x2,
          y2,
        });
      } else {
        // Vertical responsive fallback on narrow windows.
        const x1 = orbCenterX;
        const y1 = orbRect.bottom - stageRect.top;
        const x2 = tileCenterX;
        const y2 = tileRect.top - stageRect.top;
        setCoords({
          width: stageRect.width,
          height: stageRect.height,
          x1,
          y1,
          midX: x1,
          x2,
          y2,
        });
      }
    };

    computeConnector();

    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(() => computeConnector());
      if (stageRef.current) observer.observe(stageRef.current);
      if (orbRef.current) observer.observe(orbRef.current);
      if (tileRef.current) observer.observe(tileRef.current);
      window.addEventListener("resize", computeConnector);
      return () => {
        observer.disconnect();
        window.removeEventListener("resize", computeConnector);
      };
    }

    window.addEventListener("resize", computeConnector);
    return () => window.removeEventListener("resize", computeConnector);
  }, [taskTile, slot]);

  const isLeftSlot = slot === "top-left" || slot === "bottom-left";
  const verticalAlignClass =
    slot === "top-left" || slot === "top-right"
      ? "lg:self-start lg:-mt-2"
      : "lg:self-end lg:mt-6";

  const pathD = `M ${coords.x1} ${coords.y1} L ${coords.midX} ${coords.y2} L ${coords.x2} ${coords.y2}`;

  return (
    <div
      ref={stageRef}
      data-testid="orb-hud-stage"
      data-hud-slot={taskTile ? slot : "idle"}
      className="relative flex w-full max-w-6xl flex-col items-center gap-6 lg:grid lg:min-h-[300px] lg:grid-cols-[minmax(300px,1fr)_auto_minmax(300px,1fr)] lg:items-center lg:gap-10"
    >
      {taskTile && (
        <svg
          data-testid="orb-task-connector"
          data-slot={slot}
          aria-hidden="true"
          viewBox={`0 0 ${Math.max(1, coords.width)} ${Math.max(1, coords.height)}`}
          className="pointer-events-none absolute inset-0 h-full w-full overflow-visible transition-opacity duration-200"
        >
          <path
            d={pathD}
            fill="none"
            stroke="#9275E8"
            strokeWidth="1.5"
            strokeOpacity="0.55"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <circle cx={coords.x1} cy={coords.y1} r="6" fill="none" stroke="#9275E8" strokeOpacity="0.3" />
          <circle cx={coords.x1} cy={coords.y1} r="3" fill="#9275E8" />
          <circle cx={coords.x2} cy={coords.y2} r="3.5" fill="#9275E8" />
        </svg>
      )}

      {/* Left HUD wing */}
      <div
        className={`relative z-10 flex w-full justify-center lg:col-start-1 lg:justify-end ${
          isLeftSlot ? verticalAlignClass : "hidden lg:flex"
        }`}
      >
        {taskTile && isLeftSlot && (
          <div ref={tileRef} className="w-full max-w-md">
            {taskTile}
          </div>
        )}
      </div>

      {/* Central AETHER Orb core */}
      <div
        ref={orbRef}
        className="relative z-10 flex shrink-0 flex-col items-center justify-center lg:col-start-2 lg:px-4"
      >
        {orb}
      </div>

      {/* Right HUD wing */}
      <div
        className={`relative z-10 flex w-full justify-center lg:col-start-3 lg:justify-start ${
          !isLeftSlot ? verticalAlignClass : "hidden lg:flex"
        }`}
      >
        {taskTile && !isLeftSlot && (
          <div ref={tileRef} className="w-full max-w-md">
            {taskTile}
          </div>
        )}
      </div>
    </div>
  );
}
