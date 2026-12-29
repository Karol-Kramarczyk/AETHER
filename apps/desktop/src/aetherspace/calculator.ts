/** Immediate-execution calculator, like the one in Windows. Plain arithmetic: no eval, no network. */

export type Operator = "+" | "−" | "×" | "÷";
export type CalculatorKey = string;

export interface CalculatorState {
  /** What the user is typing or the last result, with a dot as the decimal separator. */
  entry: string;
  left: number | null;
  operator: Operator | null;
  /** The next digit starts a new number. */
  fresh: boolean;
  /** An operator was just pressed; another one replaces it instead of calculating. */
  pending: boolean;
  error: string | null;
  /** Newest first. */
  history: string[];
}

const HISTORY_SIZE = 3;
const MAX_DIGITS = 12;

export const EMPTY_CALCULATOR: CalculatorState = {
  entry: "0",
  left: null,
  operator: null,
  fresh: true,
  pending: false,
  error: null,
  history: [],
};

export const CALCULATOR_KEYS: CalculatorKey[] = [
  "C", "⌫", "%", "÷",
  "7", "8", "9", "×",
  "4", "5", "6", "−",
  "1", "2", "3", "+",
  "0", ",", "=",
];

/** Twelve significant digits hide binary rounding, so 0,1 + 0,2 is 0,3. */
const tidy = (value: number) => String(Number(value.toPrecision(MAX_DIGITS)));
export const formatNumber = (entry: string) => entry.replace(".", ",").replace("-", "−");

function compute(left: number, operator: Operator, right: number): number {
  switch (operator) {
    case "+":
      return left + right;
    case "−":
      return left - right;
    case "×":
      return left * right;
    case "÷":
      return left / right;
  }
}

function resolve(state: CalculatorState): CalculatorState {
  if (state.left === null || state.operator === null) {
    return { ...state, fresh: true };
  }
  const right = Number(state.entry);
  const value = compute(state.left, state.operator, right);
  if (!Number.isFinite(value)) {
    const error = right === 0 && state.operator === "÷" ? "Nie można dzielić przez zero" : "Wynik poza zakresem";
    return { ...EMPTY_CALCULATOR, history: state.history, error };
  }
  const entry = tidy(value);
  const line = `${formatNumber(tidy(state.left))} ${state.operator} ${formatNumber(tidy(right))} = ${formatNumber(entry)}`;
  return {
    ...EMPTY_CALCULATOR,
    entry,
    history: [line, ...state.history].slice(0, HISTORY_SIZE),
  };
}

export function pressKey(state: CalculatorState, key: CalculatorKey): CalculatorState {
  if (/^\d$/.test(key)) {
    if (state.fresh) {
      return { ...state, entry: key, fresh: false, pending: false, error: null };
    }
    const full = state.entry.replace(/\D/g, "").length >= MAX_DIGITS;
    return full ? state : { ...state, entry: state.entry === "0" ? key : state.entry + key };
  }
  switch (key) {
    case "C":
      return { ...EMPTY_CALCULATOR, history: state.history };
    case ",":
      if (state.fresh) {
        return { ...state, entry: "0.", fresh: false, pending: false, error: null };
      }
      return state.entry.includes(".") ? state : { ...state, entry: `${state.entry}.` };
    case "⌫": {
      if (state.fresh) {
        return { ...state, entry: "0", pending: false, error: null };
      }
      return { ...state, entry: state.entry.slice(0, -1) || "0" };
    }
    case "%": {
      // 200 + 10 % means ten percent of 200; otherwise a plain hundredth.
      const relative = state.left !== null && (state.operator === "+" || state.operator === "−");
      const value = (Number(state.entry) / 100) * (relative ? state.left! : 1);
      return { ...state, entry: tidy(value), fresh: true, pending: false };
    }
    case "=":
      return resolve(state);
    case "+":
    case "−":
    case "×":
    case "÷": {
      const ready = state.pending ? state : resolve(state);
      return ready.error
        ? ready
        : { ...ready, left: Number(ready.entry), operator: key, fresh: true, pending: true };
    }
    default:
      return state;
  }
}
