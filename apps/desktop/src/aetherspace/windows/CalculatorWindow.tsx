import { CALCULATOR_KEYS, formatNumber } from "../calculator";
import type { ArWindowProps } from "../registry";
import { useArState } from "../store";

const NAMES: Record<string, string> = { "⌫": "Usuń ostatnią cyfrę", C: "Wyczyść", "%": "Procent" };

export function CalculatorWindow({ store }: ArWindowProps) {
  const { calculator } = useArState(store);
  const { entry, left, operator, pending, error, history } = calculator;
  const shown = formatNumber(entry);
  return (
    <div className="flex h-full flex-col gap-2">
      <ol
        aria-label="Ostatnie wyniki"
        className="flex min-h-0 flex-1 flex-col-reverse overflow-hidden text-right text-xs leading-5 text-muted tabular-nums"
      >
        {history.map((line, index) => (
          <li key={`${history.length - index} ${line}`} className="shrink-0 truncate">
            {line}
          </li>
        ))}
      </ol>
      <div className="text-right">
        <p className="h-5 text-xs text-muted tabular-nums">
          {left !== null && operator && `${formatNumber(String(left))} ${operator}`}
        </p>
        <p
          role="status"
          data-testid="ar-calculator-display"
          className={`truncate leading-tight font-light tabular-nums ${
            error ? "text-lg text-danger-text" : shown.length > 10 ? "text-2xl" : "text-4xl"
          }`}
        >
          {error ?? shown}
        </p>
      </div>
      <div className="grid shrink-0 grow-[4] auto-rows-fr grid-cols-4 gap-1.5">
        {CALCULATOR_KEYS.map((key) => {
          const isOperator = "+−×÷".includes(key);
          return (
            <button
              key={key}
              type="button"
              aria-label={NAMES[key]}
              aria-pressed={isOperator ? pending && operator === key : undefined}
              onClick={() => store.pressCalculator(key)}
              className={`aether-ar-target min-h-10 rounded-xl text-lg transition ${
                key === "0" ? "col-span-2" : ""
              } ${
                key === "="
                  ? "bg-accent text-on-accent hover:bg-accent-hover"
                  : isOperator
                    ? "bg-accent/25 hover:bg-accent/45 aria-pressed:bg-accent aria-pressed:text-on-accent"
                    : "bg-tint/8 hover:bg-tint/15"
              }`}
            >
              {key}
            </button>
          );
        })}
      </div>
    </div>
  );
}
