import { useRef, useState, type FormEvent, type PointerEvent } from "react";
import type { OrbState, TaskRecord } from "../types/system";

export interface FloatingGlassOrbProps {
  state: OrbState;
  label: string;
  currentTask: TaskRecord | null;
  disabled?: boolean;
  submitting?: boolean;
  decidingApproval?: boolean;
  onSubmitCommand: (command: string) => Promise<void> | void;
  onExpandFullPanel: () => void;
  onTriggerKillSwitch: () => void;
  onCancelTask?: (taskId: string) => void;
  onApprove?: (approvalId: string) => void;
  onDeny?: (approvalId: string) => void;
}

const GLASS_STATE_STYLES: Record<
  OrbState,
  {
    coreGlow: string;
    ringBorder: string;
    badgeText: string;
    code: string;
    motion: string;
  }
> = {
  sleeping: {
    coreGlow: "from-[#2D2F3A]/65 via-[#191A20]/85 to-[#101114]/95",
    ringBorder: "border-white/15",
    badgeText: "text-[#F2F2F5]/50",
    code: "SLEEP",
    motion: "opacity-70",
  },
  idle: {
    coreGlow: "from-[#9275E8]/55 via-[#5F41B8]/40 to-[#191A20]/90",
    ringBorder: "border-[#9275E8]/55",
    badgeText: "text-[#C5B4FA]",
    code: "STANDBY",
    motion: "aether-orb-idle",
  },
  listening: {
    coreGlow: "from-[#B9A4F5]/75 via-[#7B3FE4]/55 to-[#191A20]/90",
    ringBorder: "border-[#B9A4F5]/85",
    badgeText: "text-[#E1D8FE]",
    code: "LISTENING",
    motion: "aether-orb-thinking",
  },
  thinking: {
    coreGlow: "from-[#9275E8]/70 via-[#7B3FE4]/50 to-[#191A20]/90",
    ringBorder: "border-[#9275E8]/80",
    badgeText: "text-[#D4C7FC]",
    code: "THINKING",
    motion: "aether-orb-thinking",
  },
  planning: {
    coreGlow: "from-[#9275E8]/70 via-[#7B3FE4]/50 to-[#191A20]/90",
    ringBorder: "border-[#9275E8]/80",
    badgeText: "text-[#D4C7FC]",
    code: "PLANNING",
    motion: "aether-orb-thinking",
  },
  executing: {
    coreGlow: "from-[#7B3FE4]/80 via-[#5A2EC2]/60 to-[#191A20]/90",
    ringBorder: "border-[#9275E8]",
    badgeText: "text-[#D4C7FC]",
    code: "EXECUTING",
    motion: "aether-orb-thinking",
  },
  speaking: {
    coreGlow: "from-[#5AC89A]/60 via-[#7B3FE4]/50 to-[#191A20]/90",
    ringBorder: "border-[#5AC89A]/80",
    badgeText: "text-[#BFEFD9]",
    code: "SPEAKING",
    motion: "aether-orb-thinking",
  },
  awaiting_approval: {
    coreGlow: "from-[#E5A93C]/70 via-[#9C6C1B]/45 to-[#191A20]/90",
    ringBorder: "border-[#E5A93C]/85",
    badgeText: "text-[#F2C97D]",
    code: "APPROVAL",
    motion: "aether-orb-idle",
  },
  paused: {
    coreGlow: "from-[#7AA7E8]/55 via-[#3B5998]/40 to-[#191A20]/90",
    ringBorder: "border-[#7AA7E8]/65",
    badgeText: "text-[#A7C7F5]",
    code: "PAUSED",
    motion: "aether-orb-idle",
  },
  completed: {
    coreGlow: "from-[#5AC89A]/65 via-[#2C7A5B]/45 to-[#191A20]/90",
    ringBorder: "border-[#5AC89A]/75",
    badgeText: "text-[#BFEFD9]",
    code: "VERIFIED",
    motion: "aether-orb-idle",
  },
  error: {
    coreGlow: "from-[#E05A6D]/75 via-[#8B2435]/50 to-[#191A20]/95",
    ringBorder: "border-[#E05A6D]/90",
    badgeText: "text-[#F4A6B0]",
    code: "ALERT",
    motion: "aether-orb-idle",
  },
};

export function FloatingGlassOrb({
  state,
  label,
  currentTask,
  disabled = false,
  submitting = false,
  decidingApproval = false,
  onSubmitCommand,
  onExpandFullPanel,
  onTriggerKillSwitch,
  onCancelTask,
  onApprove,
  onDeny,
}: FloatingGlassOrbProps) {
  const [popoverOpen, setPopoverOpen] = useState(false);
  const [command, setCommand] = useState("");
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
    moved: boolean;
  } | null>(null);

  const style = GLASS_STATE_STYLES[state] ?? GLASS_STATE_STYLES.idle;

  const handlePointerDown = (e: PointerEvent<HTMLButtonElement>) => {
    dragRef.current = {
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      originX: offset.x,
      originY: offset.y,
      moved: false,
    };
  };

  const handlePointerMove = (e: PointerEvent<HTMLButtonElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== e.pointerId) {
      return;
    }
    const dx = e.clientX - drag.startX;
    const dy = e.clientY - drag.startY;
    if (Math.abs(dx) > 5 || Math.abs(dy) > 5) {
      drag.moved = true;
      setOffset({ x: drag.originX + dx, y: drag.originY + dy });
    }
  };

  const handlePointerUp = () => {
    const wasMoved = dragRef.current?.moved ?? false;
    dragRef.current = null;
    if (!wasMoved) {
      setPopoverOpen((prev) => !prev);
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = command.trim();
    if (!trimmed || disabled || submitting) {
      return;
    }
    setCommand("");
    await onSubmitCommand(trimmed);
  };

  const approval = currentTask?.pending_approval ?? null;
  const isActiveTask =
    currentTask !== null &&
    ["pending", "planning", "running", "waiting_for_approval", "paused"].includes(
      currentTask.status
    );

  return (
    <div
      data-testid="floating-glass-orb-container"
      data-orb-state={state}
      style={{ transform: `translate3d(${offset.x}px, ${offset.y}px, 0)` }}
      className="relative flex flex-col items-center gap-4 select-none"
    >
      {/* Translucent "Drop of Glass" Floating Orb */}
      <button
        type="button"
        data-testid="floating-glass-orb"
        data-tauri-drag-region=""
        aria-label={`Floating Orb AETHER — ${label}`}
        aria-expanded={popoverOpen}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onDoubleClick={onExpandFullPanel}
        className={`group relative flex h-28 w-28 cursor-grab items-center justify-center rounded-full border backdrop-blur-xl transition-transform duration-200 active:cursor-grabbing hover:scale-105 focus:outline-none focus:ring-2 focus:ring-[#9275E8]/75 ${style.ringBorder} ${style.motion}`}
        style={{
          background:
            "radial-gradient(circle at 32% 28%, rgba(242,242,245,0.28) 0%, rgba(146,117,232,0.24) 36%, rgba(25,26,32,0.72) 78%, rgba(16,17,20,0.88) 100%)",
          boxShadow:
            "0 18px 42px -10px rgba(0,0,0,0.75), inset 0 1px 12px rgba(242,242,245,0.28), 0 0 36px -6px rgba(146,117,232,0.55)",
        }}
      >
        <div
          className={`pointer-events-none absolute inset-2 rounded-full bg-gradient-to-br ${style.coreGlow} blur-[1px]`}
        />
        {/* Specular glass drop reflection */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute left-5 top-3.5 h-5 w-9 -rotate-18 rounded-full bg-white/30 blur-[3px]"
        />
        <div className="relative z-10 flex flex-col items-center text-center">
          <span className="font-mono text-[9px] font-bold tracking-[0.26em] text-[#F2F2F5]/90">
            AETHER
          </span>
          <span
            data-testid="floating-orb-state-code"
            className={`mt-0.5 font-mono text-[9px] font-semibold uppercase tracking-[0.16em] ${style.badgeText}`}
          >
            {style.code}
          </span>
        </div>
      </button>

      <div className="flex items-center gap-2">
        <button
          type="button"
          data-testid="floating-expand-panel-btn"
          onClick={onExpandFullPanel}
          className="rounded-full border border-white/15 bg-[#191A20]/85 px-3 py-1 font-mono text-[10px] uppercase tracking-[0.12em] text-[#F2F2F5]/80 backdrop-blur-md transition hover:border-[#9275E8]/70 hover:text-[#F2F2F5]"
        >
          Pełny panel
        </button>
        <button
          type="button"
          data-testid="floating-kill-switch-btn"
          onClick={onTriggerKillSwitch}
          title="Globalny Kill-Switch (Ctrl+Alt+F9)"
          className="rounded-full border border-[#E05A6D]/45 bg-[#E05A6D]/15 px-3 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] backdrop-blur-md transition hover:bg-[#E05A6D]/30"
        >
          Kill-Switch · Ctrl+Alt+F9
        </button>
      </div>

      {/* Compact slide-out command & task popover on single click */}
      {popoverOpen && (
        <div
          data-testid="floating-orb-popover"
          className="w-80 space-y-3 rounded-2xl border border-[#9275E8]/40 bg-[#191A20]/90 p-3.5 text-xs text-[#F2F2F5] shadow-[0_20px_50px_rgba(0,0,0,0.75)] backdrop-blur-xl"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#C5B4FA]">
              {label}
            </span>
            <button
              type="button"
              onClick={() => setPopoverOpen(false)}
              className="text-[11px] text-[#F2F2F5]/55 hover:text-[#F2F2F5]"
              aria-label="Zamknij kompaktowy kafelek"
            >
              ×
            </button>
          </div>

          <form onSubmit={(e) => void handleSubmit(e)} className="flex items-center gap-1.5">
            <input
              type="text"
              data-testid="floating-command-input"
              aria-label="Szybkie polecenie Floating Orb"
              value={command}
              disabled={disabled || submitting}
              onChange={(e) => setCommand(e.target.value)}
              placeholder="Wpisz polecenie..."
              className="min-w-0 flex-1 rounded-lg border border-white/15 bg-[#101114]/90 px-2.5 py-1.5 text-xs text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:border-[#9275E8] focus:outline-none"
            />
            <button
              type="submit"
              disabled={disabled || submitting || !command.trim()}
              className="rounded-lg bg-[#9275E8] px-3 py-1.5 font-mono text-[10px] font-bold uppercase tracking-[0.1em] text-[#101114] transition hover:bg-[#A890EE] disabled:opacity-40"
            >
              Wykonaj
            </button>
          </form>

          {currentTask && (
            <div
              data-testid="floating-orb-task-summary"
              className="space-y-2 rounded-xl border border-white/10 bg-[#101114]/85 p-2.5"
            >
              <div className="flex items-center justify-between gap-2">
                <p className="truncate font-semibold text-[#F2F2F5]">{currentTask.title}</p>
                <span className="shrink-0 font-mono text-[10px] text-[#C5B4FA]">
                  {currentTask.progress.completed_steps}/{currentTask.progress.total_steps}
                </span>
              </div>
              {currentTask.current_step && (
                <p className="text-[11px] text-[#F2F2F5]/70">{currentTask.current_step.title}</p>
              )}

              {approval && onApprove && onDeny && (
                <div className="space-y-1.5 border-t border-white/10 pt-2">
                  <p className="text-[11px] text-[#F2C97D]">
                    Zgoda {approval.risk_level}: {approval.operation_summary}
                  </p>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      disabled={decidingApproval}
                      onClick={() => onApprove(approval.id)}
                      className="flex-1 rounded-md bg-[#5AC89A]/25 px-2 py-1 font-mono text-[10px] font-semibold uppercase text-[#BFEFD9] hover:bg-[#5AC89A]/35 disabled:opacity-40"
                    >
                      Zatwierdź
                    </button>
                    <button
                      type="button"
                      disabled={decidingApproval}
                      onClick={() => onDeny(approval.id)}
                      className="flex-1 rounded-md bg-[#E05A6D]/20 px-2 py-1 font-mono text-[10px] font-semibold uppercase text-[#F4A6B0] hover:bg-[#E05A6D]/30 disabled:opacity-40"
                    >
                      Odrzuć
                    </button>
                  </div>
                </div>
              )}

              {isActiveTask && onCancelTask && (
                <button
                  type="button"
                  onClick={() => onCancelTask(currentTask.id)}
                  className="w-full rounded-md border border-[#E05A6D]/40 bg-[#E05A6D]/10 py-1 font-mono text-[10px] uppercase tracking-[0.1em] text-[#F4A6B0] hover:bg-[#E05A6D]/20"
                >
                  Zatrzymaj zadanie
                </button>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
