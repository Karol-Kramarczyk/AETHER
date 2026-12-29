import { memo, useRef, useState, type PointerEvent } from "react";
import { ApiClientError } from "../../services/apiClient";
import { isHandEvent } from "../handPointer";
import type { ArWindowProps } from "../registry";
import { INK_COLORS, useArState, type Stroke } from "../store";
import { AR_BUTTON, AR_FIELD } from "./shared";

/** Quadratic segments through the midpoints turn sampled points into a smooth line. */
export function strokePath(points: Stroke["points"]): string {
  const at = ([x, y]: [number, number]) => `${(x * 1000).toFixed(1)} ${(y * 1000).toFixed(1)}`;
  const [first, ...rest] = points;
  if (rest.length === 0) {
    return `M${at(first)}L${at(first)}`;
  }
  const curves = rest
    .slice(0, -1)
    .map((point, i) => `Q${at(point)} ${at([(point[0] + rest[i + 1][0]) / 2, (point[1] + rest[i + 1][1]) / 2])}`);
  return `M${at(first)}${curves.join("")}L${at(rest[rest.length - 1])}`;
}

const StrokePath = memo(function StrokePath({ stroke }: { stroke: Stroke }) {
  return (
    <path
      d={strokePath(stroke.points)}
      stroke={stroke.color}
      strokeWidth={5}
      strokeLinecap="round"
      strokeLinejoin="round"
      fill="none"
      vectorEffect="non-scaling-stroke"
    />
  );
});

export function BoardWindow({ store, context }: ArWindowProps) {
  const { strokes, ink, note } = useArState(store);
  const drawing = useRef<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const locate = (e: PointerEvent<HTMLElement>): [number, number] => {
    const rect = e.currentTarget.getBoundingClientRect();
    const relative = (value: number, size: number) => Math.min(1, Math.max(0, value / (size || 1)));
    return [relative(e.clientX - rect.left, rect.width), relative(e.clientY - rect.top, rect.height)];
  };
  const stop = (e: PointerEvent) => {
    if (drawing.current === e.pointerId) {
      drawing.current = null;
    }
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
      <div className="flex items-center gap-1.5">
        {INK_COLORS.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            aria-label={`Kolor: ${label}`}
            aria-pressed={ink === value}
            onClick={() => store.setInk(value)}
            className={`aether-ar-target h-11 w-11 shrink-0 rounded-full border-2 p-1.5 ${
              ink === value ? "border-white" : "border-transparent"
            }`}
          >
            <span className="block h-full w-full rounded-full" style={{ background: value }} />
          </button>
        ))}
        <span className="flex-1" />
        <button
          type="button"
          disabled={strokes.length === 0}
          onClick={() => store.undoStroke()}
          className={AR_BUTTON}
        >
          Cofnij
        </button>
        <button
          type="button"
          disabled={strokes.length === 0}
          onClick={() => store.clearStrokes()}
          className={AR_BUTTON}
        >
          Wyczyść
        </button>
      </div>

      <div
        data-ar-canvas=""
        data-testid="ar-board-canvas"
        onPointerDown={(e) => {
          if (e.button !== 0 || drawing.current !== null) {
            return;
          }
          drawing.current = e.pointerId;
          if (!isHandEvent(e)) {
            e.currentTarget.setPointerCapture?.(e.pointerId);
          }
          store.beginStroke(locate(e));
        }}
        onPointerMove={(e) => {
          if (drawing.current === e.pointerId) {
            store.extendStroke(locate(e));
          }
        }}
        onPointerUp={stop}
        onPointerCancel={stop}
        className="relative min-h-0 flex-1 cursor-crosshair touch-none overflow-hidden rounded-xl border border-dashed border-white/20"
      >
        {strokes.length === 0 && (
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
