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

export interface OrbHudStageProps {
  orb: ReactNode;
  taskTile?: ReactNode | null;
  taskId?: string | null;
  initialSlot?: HudSlot;
  chatTile?: ReactNode | null;
  chatKey?: string | null;
  initialChatSlot?: HudSlot;
  heavyBrainEnabled?: boolean;
  heavyBrainAvailable?: boolean;
  heavyBrainModel?: string | null;
  heavyBrainDisabled?: boolean;
  onToggleHeavyBrain?: () => void;
  heavyBrainTile?: ReactNode | null;
  pluginFactoryTile?: ReactNode | null;
}

function isLeftHudSlot(slot: HudSlot): boolean {
  return slot === "top-left" || slot === "bottom-left";
}

function oppositeSlot(slot: HudSlot): HudSlot {
  switch (slot) {
    case "top-left":
      return "bottom-right";
    case "bottom-left":
      return "top-right";
    case "top-right":
      return "bottom-left";
    case "bottom-right":
      return "top-left";
  }
}

function oppositeWingSlots(slot: HudSlot): readonly HudSlot[] {
  return isLeftHudSlot(slot)
    ? (["top-right", "bottom-right"] as const)
    : (["top-left", "bottom-left"] as const);
}

function pickNextSlot(
  previous: HudSlot | null,
  allowedPool: readonly HudSlot[] = HUD_SLOTS
): HudSlot {
  const candidates = previous ? allowedPool.filter((s) => s !== previous) : allowedPool;
  const pool = candidates.length > 0 ? candidates : allowedPool;
  const idx = Math.floor(Math.random() * pool.length);
  return pool[idx] ?? allowedPool[0] ?? "top-right";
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

function computeConnectorCoords(
  stageEl: HTMLDivElement | null,
  orbEl: HTMLDivElement | null,
  tileEl: HTMLDivElement | null,
  slot: HudSlot
): ConnectorCoords {
  if (!stageEl || !orbEl || !tileEl) {
    return fallbackCoordsForSlot(slot);
  }

  const stageRect = stageEl.getBoundingClientRect();
  const orbRect = orbEl.getBoundingClientRect();
  const tileRect = tileEl.getBoundingClientRect();

  if (stageRect.width < 10 || orbRect.width < 10 || tileRect.width < 10) {
    return fallbackCoordsForSlot(slot);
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
    return {
      width: stageRect.width,
      height: stageRect.height,
      x1,
      y1,
      midX,
      x2,
      y2,
    };
  }

  // Vertical responsive fallback on narrow windows.
  const isAbove = tileCenterY < orbCenterY;
  const x1 = orbCenterX;
  const y1 = isAbove ? orbRect.top - stageRect.top : orbRect.bottom - stageRect.top;
  const x2 = tileCenterX;
  const y2 = isAbove ? tileRect.bottom - stageRect.top : tileRect.top - stageRect.top;
  return {
    width: stageRect.width,
    height: stageRect.height,
    x1,
    y1,
    midX: x1,
    x2,
    y2,
  };
}

function verticalAlignClassForSlot(slot: HudSlot): string {
  return slot === "top-left" || slot === "top-right"
    ? "lg:self-start"
    : "lg:self-end lg:mt-6";
}

interface HudConnectorSvgProps {
  testId: string;
  slot: HudSlot;
  coords: ConnectorCoords;
}

function HudConnectorSvg({ testId, slot, coords }: HudConnectorSvgProps) {
  const pathD = `M ${coords.x1} ${coords.y1} L ${coords.midX} ${coords.y2} L ${coords.x2} ${coords.y2}`;
  const originDiamond = `${coords.x1},${coords.y1 - 5} ${coords.x1 + 5},${coords.y1} ${coords.x1},${coords.y1 + 5} ${coords.x1 - 5},${coords.y1}`;
  const targetDiamond = `${coords.x2},${coords.y2 - 5} ${coords.x2 + 5},${coords.y2} ${coords.x2},${coords.y2 + 5} ${coords.x2 - 5},${coords.y2}`;

  return (
    <svg
      data-testid={testId}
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
        strokeOpacity="0.72"
        strokeLinecap="square"
        strokeLinejoin="miter"
      />
      {/* Origin tactical reticle node */}
      <polygon
        points={originDiamond}
        fill="#0A0B0E"
        stroke="#7B3FE4"
        strokeWidth="1.25"
        strokeOpacity="0.9"
      />
      <circle cx={coords.x1} cy={coords.y1} r="2" fill="#9275E8" />
      {/* Elbow telemetry micro-node */}
      <rect
        x={coords.midX - 2.5}
        y={coords.y2 - 2.5}
        width="5"
        height="5"
        fill="#0A0B0E"
        stroke="#9275E8"
        strokeWidth="1.2"
      />
      {/* Target lock reticle endpoint */}
      <polygon
        points={targetDiamond}
        fill="#0A0B0E"
        stroke="#9275E8"
        strokeWidth="1.35"
      />
      <line
        x1={coords.x2 - 8}
        y1={coords.y2}
        x2={coords.x2 - 5}
        y2={coords.y2}
        stroke="#7B3FE4"
        strokeWidth="1"
        strokeOpacity="0.75"
      />
      <line
        x1={coords.x2 + 5}
        y1={coords.y2}
        x2={coords.x2 + 8}
        y2={coords.y2}
        stroke="#7B3FE4"
        strokeWidth="1"
        strokeOpacity="0.75"
      />
      <circle cx={coords.x2} cy={coords.y2} r="2.2" fill="#C5B4FA" />
    </svg>
  );
}

export function OrbHudStage({
  orb,
  taskTile = null,
  taskId = null,
  initialSlot,
  chatTile = null,
  chatKey = null,
  initialChatSlot,
  heavyBrainEnabled = false,
  heavyBrainAvailable = false,
  heavyBrainModel = null,
  heavyBrainDisabled = false,
  onToggleHeavyBrain,
  heavyBrainTile = null,
  pluginFactoryTile = null,
}: OrbHudStageProps) {
  const [taskSlot, setTaskSlot] = useState<HudSlot>(initialSlot ?? "top-right");
  const [chatSlot, setChatSlot] = useState<HudSlot>(
    initialChatSlot ?? (initialSlot && isLeftHudSlot(initialSlot) ? "top-right" : "top-left")
  );
  const lastTaskIdRef = useRef<string | null>(null);
  const lastChatKeyRef = useRef<string | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const orbRef = useRef<HTMLDivElement | null>(null);
  const taskTileRef = useRef<HTMLDivElement | null>(null);
  const chatTileRef = useRef<HTMLDivElement | null>(null);

  const hasTask = Boolean(taskTile);
  const hasChat = Boolean(chatTile);

  // Guarantee non-overlapping wings whenever both task tile and chat bubble are active.
  const effectiveTaskSlot: HudSlot = taskSlot;
  const effectiveChatSlot: HudSlot =
    hasTask && hasChat && isLeftHudSlot(chatSlot) === isLeftHudSlot(effectiveTaskSlot)
      ? oppositeSlot(effectiveTaskSlot)
      : chatSlot;

  const [taskCoords, setTaskCoords] = useState<ConnectorCoords>(() =>
    fallbackCoordsForSlot(effectiveTaskSlot)
  );
  const [chatCoords, setChatCoords] = useState<ConnectorCoords>(() =>
    fallbackCoordsForSlot(effectiveChatSlot)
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
        setTaskSlot(initialSlot);
      } else {
        setTaskSlot((prev) => pickNextSlot(prev));
      }
    }
  }, [taskId, initialSlot]);

  // Pick a fresh HUD slot whenever a new chat session starts, keeping it stable while streaming.
  useEffect(() => {
    const resolvedKey = chatKey ?? (hasChat ? "__active_chat__" : null);
    if (!resolvedKey) {
      lastChatKeyRef.current = null;
      return;
    }
    if (lastChatKeyRef.current !== resolvedKey) {
      lastChatKeyRef.current = resolvedKey;
      if (initialChatSlot) {
        setChatSlot(initialChatSlot);
      } else {
        const pool = hasTask ? oppositeWingSlots(effectiveTaskSlot) : HUD_SLOTS;
        setChatSlot((prev) => pickNextSlot(prev, pool));
      }
    }
  }, [chatKey, hasChat, hasTask, initialChatSlot, effectiveTaskSlot]);

  useLayoutEffect(() => {
    if (!hasTask && !hasChat) {
      return;
    }

    const computeConnectors = () => {
      if (hasTask) {
        setTaskCoords(
          computeConnectorCoords(
            stageRef.current,
            orbRef.current,
            taskTileRef.current,
            effectiveTaskSlot
          )
        );
      }
      if (hasChat) {
        setChatCoords(
          computeConnectorCoords(
            stageRef.current,
            orbRef.current,
            chatTileRef.current,
            effectiveChatSlot
          )
        );
      }
    };

    computeConnectors();

    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(() => computeConnectors());
      if (stageRef.current) observer.observe(stageRef.current);
      if (orbRef.current) observer.observe(orbRef.current);
      if (taskTileRef.current) observer.observe(taskTileRef.current);
      if (chatTileRef.current) observer.observe(chatTileRef.current);
      window.addEventListener("resize", computeConnectors);
      return () => {
        observer.disconnect();
        window.removeEventListener("resize", computeConnectors);
      };
    }

    window.addEventListener("resize", computeConnectors);
    return () => window.removeEventListener("resize", computeConnectors);
  }, [hasTask, hasChat, effectiveTaskSlot, effectiveChatSlot, taskTile, chatTile]);

  const taskOnLeft = hasTask && isLeftHudSlot(effectiveTaskSlot);
  const taskOnRight = hasTask && !taskOnLeft;
  const chatOnLeft = hasChat && isLeftHudSlot(effectiveChatSlot);
  const chatOnRight = hasChat && !chatOnLeft;

  const leftActiveSlot = taskOnLeft ? effectiveTaskSlot : chatOnLeft ? effectiveChatSlot : null;
  const rightActiveSlot = taskOnRight ? effectiveTaskSlot : chatOnRight ? effectiveChatSlot : null;

  const primaryHudSlot = hasTask
    ? effectiveTaskSlot
    : hasChat
      ? effectiveChatSlot
      : "idle";

  return (
    <div
      ref={stageRef}
      data-testid="orb-hud-stage"
      data-hud-slot={primaryHudSlot}
      data-task-slot={hasTask ? effectiveTaskSlot : "none"}
      data-chat-slot={hasChat ? effectiveChatSlot : "none"}
      className="relative flex w-full max-w-6xl flex-col items-center gap-6 lg:grid lg:min-h-[300px] lg:grid-cols-[minmax(300px,1fr)_auto_minmax(300px,1fr)] lg:items-center lg:gap-10"
    >
      {hasTask && (
        <HudConnectorSvg
          testId="orb-task-connector"
          slot={effectiveTaskSlot}
          coords={taskCoords}
        />
      )}

      {hasChat && (
        <HudConnectorSvg
          testId="orb-chat-connector"
          slot={effectiveChatSlot}
          coords={chatCoords}
        />
      )}

      {/* Left HUD wing */}
      <div
        className={`relative z-10 order-2 flex w-full justify-center lg:order-none lg:col-start-1 lg:justify-end ${
          leftActiveSlot ? verticalAlignClassForSlot(leftActiveSlot) : "hidden lg:flex"
        }`}
      >
        {taskOnLeft && (
          <div
            ref={taskTileRef}
            data-testid="orb-hud-task-slot"
            data-slot={effectiveTaskSlot}
            className="w-full max-w-md"
          >
            {taskTile}
          </div>
        )}
        {chatOnLeft && (
          <div
            ref={chatTileRef}
            data-testid="orb-hud-chat-slot"
            data-slot={effectiveChatSlot}
            className="w-full max-w-md"
          >
            {chatTile}
          </div>
        )}
      </div>

      {/* Central AETHER Orb core + Heavy Brain toggle */}
      <div
        ref={orbRef}
        className="relative z-10 order-1 flex shrink-0 flex-col items-center justify-center gap-3 lg:order-none lg:col-start-2 lg:px-4"
      >
        {orb}

        {onToggleHeavyBrain && (
          <button
            type="button"
            data-testid="heavy-brain-toggle"
            aria-pressed={heavyBrainEnabled}
            disabled={heavyBrainDisabled}
            onClick={onToggleHeavyBrain}
            title={
              heavyBrainAvailable
                ? `Heavy Brain (${heavyBrainModel ?? "Gemini API"}) — każdorazowo wymaga zgody R2 przed wysłaniem danych`
                : "Heavy Brain (Gemini API) — wymaga konfiguracji klucza w Settings"
            }
            className={`aether-cut-sm inline-flex items-center gap-2 border px-3.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] transition disabled:cursor-not-allowed disabled:opacity-45 ${
              heavyBrainEnabled
                ? "border-[#7B3FE4] bg-[#7B3FE4]/25 text-[#F2F2F5] shadow-[0_0_24px_-4px_rgba(123,63,228,0.85)] hover:bg-[#7B3FE4]/35"
                : "border-white/15 bg-[#13151B] text-[#F2F2F5]/80 hover:border-[#9275E8]/70 hover:text-[#F2F2F5]"
            }`}
          >
            <span
              aria-hidden="true"
              className={`h-1.5 w-1.5 rotate-45 transition-colors ${
                heavyBrainEnabled
                  ? "bg-[#C5B4FA]"
                  : heavyBrainAvailable
                    ? "bg-[#9275E8]/60"
                    : "bg-[#E5A93C]/80"
              }`}
            />
            <span>Heavy Brain</span>
            <span
              className={`rounded-[2px] border px-1.5 py-0.5 text-[9px] tabular-nums ${
                heavyBrainEnabled
                  ? "border-[#9275E8]/60 bg-[#7B3FE4]/40 text-[#D4C7FC]"
                  : "border-white/10 bg-[#0A0B0E] text-[#F2F2F5]/65"
              }`}
            >
              {heavyBrainEnabled ? "ON" : "R2"}
            </span>
          </button>
        )}
      </div>

      {/* Right HUD wing */}
      <div
        className={`relative z-10 order-3 flex w-full justify-center lg:order-none lg:col-start-3 lg:justify-start ${
          rightActiveSlot ? verticalAlignClassForSlot(rightActiveSlot) : "hidden lg:flex"
        }`}
      >
        {taskOnRight && (
          <div
            ref={taskTileRef}
            data-testid="orb-hud-task-slot"
            data-slot={effectiveTaskSlot}
            className="w-full max-w-md"
          >
            {taskTile}
          </div>
        )}
        {chatOnRight && (
          <div
            ref={chatTileRef}
            data-testid="orb-hud-chat-slot"
            data-slot={effectiveChatSlot}
            className="w-full max-w-md"
          >
            {chatTile}
          </div>
        )}
      </div>

      {/* Heavy Brain R2 consent / missing API key card docked inside HUD stage */}
      {heavyBrainTile && (
        <div
          data-testid="orb-hud-heavy-brain-slot"
          className="relative z-20 order-4 flex w-full justify-center lg:col-span-3"
        >
          <div className="w-full max-w-xl">{heavyBrainTile}</div>
        </div>
      )}

      {/* Contextual Self-Healing Plugin Factory approval card docked when candidates await approval */}
      {pluginFactoryTile && (
        <div
          data-testid="orb-hud-plugin-factory-slot"
          className="relative z-20 order-5 flex w-full justify-center lg:col-span-3"
        >
          <div className="w-full max-w-xl">{pluginFactoryTile}</div>
        </div>
      )}
    </div>
  );
}
