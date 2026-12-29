import { memo, useEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";
import {
  DownloadIcon,
  EraserIcon,
  LaserIcon,
  PenIcon,
  TrashIcon,
  UndoIcon,
} from "../../components/icons";
import { ApiClientError } from "../../services/apiClient";
import {
  BRUSHES,
  INK_COLORS,
  laserOpacity,
  liveLaser,
  strokePath,
  strokesToPng,
  type BoardPoint,
  type BoardTool,
  type LaserPoint,
  type Stroke,
} from "../board";
import { isHandEvent } from "../handPointer";
import type { ArWindowProps } from "../registry";
import { useArState } from "../store";
import { AR_BUTTON, AR_FIELD } from "./shared";

const TOOLS: Array<{ id: BoardTool; label: string; icon: ReactNode }> = [
  { id: "pen", label: "Pióro", icon: <PenIcon /> },
  { id: "eraser", label: "Gumka", icon: <EraserIcon /> },
  { id: "laser", label: "Laser (znika po 1,5 s)", icon: <LaserIcon /> },
];

const StrokePath = memo(function StrokePath({ stroke }: { stroke: Stroke }) {
  return (
    <path
      d={strokePath(stroke.points)}
      stroke={stroke.color}
      strokeWidth={stroke.width}
      strokeLinecap="round"
      strokeLinejoin="round"
      fill="none"
      vectorEffect="non-scaling-stroke"
    />
  );
});

/** A thin line with a soft glow; every piece fades on its own, so the trail melts from its tail. */
function LaserTrail({ points, now }: { points: LaserPoint[]; now: number }) {
  return (
    <g data-testid="ar-board-laser" stroke="#7B3FE4" strokeLinecap="round">
      {points.map((point, index) => {
        const from = point.start || index === 0 ? point : points[index - 1];
        const line = {
          x1: from.at[0] * 1000,
          y1: from.at[1] * 1000,
          x2: point.at[0] * 1000,
          y2: point.at[1] * 1000,
          vectorEffect: "non-scaling-stroke",
        };
        return (
          <g key={`${point.t} ${index}`} opacity={laserOpacity(point, now)}>
            <line {...line} strokeWidth={12} strokeOpacity={0.3} />
            <line {...line} strokeWidth={3} />
          </g>
        );
      })}
    </g>
  );
}

function ToolButton(props: {
  label: string;
  pressed?: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={props.label}
      title={props.label}
      aria-pressed={props.pressed}
      disabled={props.disabled}
      onClick={props.onClick}
      className={`aether-ar-target flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition disabled:opacity-35 ${
        props.pressed ? "bg-[#7B3FE4]/60 text-white" : "bg-white/8 text-white/80 hover:bg-white/15"
      }`}
    >
      {props.children}
    </button>
  );
}

function sketchName(): string {
  const now = new Date();
  const two = (value: number) => String(value).padStart(2, "0");
  return `aether-szkic-${now.getFullYear()}${two(now.getMonth() + 1)}${two(now.getDate())}-${two(now.getHours())}${two(now.getMinutes())}.png`;
}

export function BoardWindow({ store, context }: ArWindowProps) {
  const { strokes, strokeHistory, tool, ink, brush, note } = useArState(store);
  const drawing = useRef<{ id: number; tool: BoardTool } | null>(null);
  const canvasRef = useRef<HTMLDivElement | null>(null);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [laser, setLaser] = useState<{ points: LaserPoint[]; now: number }>({ points: [], now: 0 });
  const laserOn = laser.points.length > 0;

  useEffect(() => {
    if (!laserOn) {
      return;
    }
    let frame = 0;
    const fade = () => {
      const now = performance.now();
      setLaser(({ points }) => ({ points: liveLaser(points, now), now }));
      frame = requestAnimationFrame(fade);
    };
    frame = requestAnimationFrame(fade);
    return () => cancelAnimationFrame(frame);
  }, [laserOn]);

  const canvasSize = () => ({
    width: canvasRef.current?.clientWidth || 1,
    height: canvasRef.current?.clientHeight || 1,
  });
  const locate = (e: PointerEvent<HTMLElement>): BoardPoint => {
    const rect = e.currentTarget.getBoundingClientRect();
    const relative = (value: number, size: number) => Math.min(1, Math.max(0, value / (size || 1)));
    return [relative(e.clientX - rect.left, rect.width), relative(e.clientY - rect.top, rect.height)];
  };
  const shine = (at: BoardPoint, start: boolean) => {
    const t = performance.now();
    setLaser(({ points }) => ({ points: [...points, { at, t, start }], now: t }));
  };

  const begin = (e: PointerEvent<HTMLElement>) => {
    if (e.button !== 0 || drawing.current) {
      return;
    }
    drawing.current = { id: e.pointerId, tool };
    if (!isHandEvent(e)) {
      e.currentTarget.setPointerCapture?.(e.pointerId);
    }
    const at = locate(e);
    if (tool === "pen") {
      store.beginStroke(at);
    } else if (tool === "laser") {
      shine(at, true);
    } else {
      store.beginErase();
      store.erase(at, canvasSize());
    }
  };
  const draw = (e: PointerEvent<HTMLElement>) => {
    if (drawing.current?.id !== e.pointerId) {
      return;
    }
    const at = locate(e);
    if (drawing.current.tool === "pen") {
      store.extendStroke(at);
    } else if (drawing.current.tool === "laser") {
      shine(at, false);
    } else {
      store.erase(at, canvasSize());
    }
  };
  const stop = (e: PointerEvent) => {
    if (drawing.current?.id === e.pointerId) {
      drawing.current = null;
    }
  };

  const savePng = async () => {
    setFeedback(null);
    const png = await strokesToPng(strokes, canvasSize()).catch(() => null);
    if (!png) {
      setFeedback("Nie udało się zapisać szkicu.");
      return;
    }
    const url = URL.createObjectURL(png);
    const link = document.createElement("a");
    link.href = url;
    link.download = sketchName();
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
    setFeedback(`Szkic zapisany w pobranych plikach: ${link.download}`);
  };

  const saveNote = async () => {
    setSaving(true);
    setFeedback(null);
    try {
      const content = note.trim();
      // Unconfirmed entries stay on this computer: only confirmed ones are added to Gemini prompts.
      await context.transport.createMemory({
        category: "user",
        key: `ar_note_${Date.now()}`,
        title: `Notatka AR: ${content.split("\n")[0].slice(0, 60)}`,
        content,
        source: "aetherspace_note",
        confirmed: false,
      });
      setFeedback("Zapisano w Settings → Pamięć i Playbooki.");
    } catch (err) {
      setFeedback(err instanceof ApiClientError ? err.message : "Nie udało się zapisać notatki.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex h-full flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        {TOOLS.map(({ id, label, icon }) => (
          <ToolButton key={id} label={label} pressed={tool === id} onClick={() => store.setTool(id)}>
            {icon}
          </ToolButton>
        ))}
        <ToolButton
          label="Cofnij"
          disabled={strokeHistory.length === 0}
          onClick={() => store.undoStroke()}
        >
          <UndoIcon />
        </ToolButton>
        <ToolButton
          label="Wyczyść"
          disabled={strokes.length === 0}
          onClick={() => store.clearStrokes()}
        >
          <TrashIcon />
        </ToolButton>
        <ToolButton
          label="Zapisz szkic (PNG)"
          disabled={strokes.length === 0}
          onClick={() => void savePng()}
        >
          <DownloadIcon />
        </ToolButton>
        <span className="flex gap-1.5">
          {INK_COLORS.map(({ value, label }) => (
            <button
              key={value}
              type="button"
              aria-label={`Kolor: ${label}`}
              aria-pressed={ink === value}
              onClick={() => store.setInk(value)}
              className={`aether-ar-target h-10 w-10 shrink-0 rounded-full border-2 p-1.5 ${
                ink === value ? "border-white" : "border-transparent"
              }`}
            >
              <span className="block h-full w-full rounded-full" style={{ background: value }} />
            </button>
          ))}
        </span>
        <span className="flex gap-1.5">
          {BRUSHES.map(({ width, label }) => (
            <ToolButton
              key={width}
              label={`Pędzel: ${label}`}
              pressed={brush === width}
              onClick={() => store.setBrush(width)}
            >
              <span className="rounded-full bg-white" style={{ width: width + 1, height: width + 1 }} />
            </ToolButton>
          ))}
        </span>
      </div>

      <div
        ref={canvasRef}
        data-ar-canvas=""
        data-testid="ar-board-canvas"
        onPointerDown={begin}
        onPointerMove={draw}
        onPointerUp={stop}
        onPointerCancel={(e) => {
          // A second hand came to resize the window: forget the dot this hand has just made.
          const last = strokes[strokes.length - 1];
          if (drawing.current?.id === e.pointerId && drawing.current.tool === "pen" && last?.points.length < 5) {
            store.undoStroke();
          }
          stop(e);
        }}
        className="relative min-h-0 flex-1 cursor-crosshair touch-none overflow-hidden rounded-xl border border-dashed border-white/20"
      >
        {strokes.length === 0 && !laserOn && (
          <p className="pointer-events-none absolute inset-0 flex items-center justify-center text-[13px] text-white/60">
            Złącz kciuk z palcem wskazującym i rysuj
          </p>
        )}
        <svg
          aria-hidden="true"
          viewBox="0 0 1000 1000"
          preserveAspectRatio="none"
          className="pointer-events-none absolute inset-0 h-full w-full"
        >
          {strokes.map((stroke, index) => (
            <StrokePath key={index} stroke={stroke} />
          ))}
          {laserOn && <LaserTrail points={laser.points} now={laser.now} />}
        </svg>
      </div>

      <div className="flex gap-2">
        <textarea
          aria-label="Notatka tekstowa"
          rows={1}
          maxLength={4000}
          value={note}
          onChange={(e) => store.setNote(e.target.value)}
          placeholder="Notatka tekstowa"
          className={`${AR_FIELD} resize-none`}
        />
        <button
          type="button"
          disabled={saving || !note.trim()}
          onClick={() => void saveNote()}
          className={AR_BUTTON}
        >
          {saving ? "Zapisuję…" : "Zapisz"}
        </button>
      </div>
      {feedback && (
        <p role="status" className="text-xs text-white/70">
          {feedback}
        </p>
      )}
    </div>
  );
}
