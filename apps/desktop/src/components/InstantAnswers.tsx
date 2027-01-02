import type { InstantAnswer } from "../services/instantAnswer";

/** The color itself, beside its value. */
export function ColorSwatch({ color }: { color: string }) {
  return (
    <span
      aria-hidden="true"
      data-testid="color-swatch"
      className="inline-block h-4 w-4 shrink-0 rounded border border-edge"
      style={{ backgroundColor: color }}
    />
  );
}

/** Results above the buttons of the command bar; Enter copies the first one, a click copies the chosen one. */
export function InstantAnswers({ answers, onCopy }: { answers: InstantAnswer[]; onCopy: (value: string) => void }) {
  if (answers.length === 0) {
    return null;
  }
  return (
    <ul aria-label="Wynik" data-testid="instant-answers" className="rounded-lg border border-edge bg-elevated p-1">
      {answers.map((answer, position) => (
        <li key={answer.id}>
          <button
            type="button"
            title="Kopiuj wynik"
            onClick={() => onCopy(answer.value)}
            className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left ${position === 0 ? "bg-accent/30" : "lit-tint/6"}`}
          >
            {answer.swatch && <ColorSwatch color={answer.swatch} />}
            <span className="min-w-0 flex-1 truncate font-mono text-[13px]">{answer.value}</span>
            <span className="shrink-0 text-[11px] text-muted">{position === 0 ? "Enter kopiuje" : answer.hint}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
