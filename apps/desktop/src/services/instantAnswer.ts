import { hexToRgb, hslText, hslToRgb, rgbText, rgbToHex, type Rgb } from "./color";

/** An answer that needs neither AI nor the network. The first of a list is what Enter copies. */
export interface InstantAnswer {
  id: string;
  /** Exactly what is copied. */
  value: string;
  /** What the value is, e.g. the question itself or the name of a color format. */
  hint: string;
  /** Color of a small sample. */
  swatch?: string;
}

const MAX_CHARS = 200;

// --- arithmetic: a small recursive parser, so nothing typed is ever run as code -------------------------------

type Token = number | string;
/** `percent` is a number written with "%" and not used yet: 200 + 10% is 220, not 200.1. */
interface Value {
  value: number;
  percent?: boolean;
}

const TOKEN = /\s*(?:(\d+(?:\.\d+)?(?:e[+-]?\d+)?|\.\d+)|(\*\*|[-+*/^%()])|(of|z|ze)(?![\p{L}\d]))/iuy;

function tokenize(text: string): Token[] | null {
  const source = text
    .replace(/[×·⋅]/g, "*")
    .replace(/[÷:]/g, "/")
    .replace(/[−–]/g, "-")
    // 1920 x 1080
    .replace(/(?<=[\d)]\s*)x(?=\s*[\d(])/gi, "*")
    .trimEnd();
  const tokens: Token[] = [];
  TOKEN.lastIndex = 0;
  while (TOKEN.lastIndex < source.length) {
    const match = TOKEN.exec(source);
    if (!match) {
      return null;
    }
    tokens.push(match[1] ? Number(match[1]) : match[2] === "**" ? "^" : (match[2] ?? "of"));
  }
  return tokens;
}

class Parser {
  private at = 0;
  /** Whether anything was counted; a number alone is not a question. */
  counted = false;

  constructor(private readonly tokens: Token[]) {}

  parse(): number | null {
    const result = this.sum();
    return this.at === this.tokens.length ? this.plain(result) : null;
  }

  private plain({ value, percent }: Value): number {
    return percent ? value / 100 : value;
  }

  private take(...wanted: string[]): string | null {
    const token = this.tokens[this.at];
    if (typeof token === "string" && wanted.includes(token)) {
      this.at += 1;
      return token;
    }
    return null;
  }

  private sum(): Value {
    let left = this.product();
    for (let sign = this.take("+", "-"); sign; sign = this.take("+", "-")) {
      const right = this.product();
      const base = this.plain(left);
      const change = right.percent && !left.percent ? (base * right.value) / 100 : this.plain(right);
      left = { value: sign === "+" ? base + change : base - change };
      this.counted = true;
    }
    return left;
  }

  private product(): Value {
    let left = this.signed();
    for (let sign = this.take("*", "/", "%", "of"); sign; sign = this.take("*", "/", "%", "of")) {
      if (sign === "of" && !left.percent) {
        return { value: NaN };
      }
      const a = this.plain(left);
      const b = this.plain(this.signed());
      left = { value: sign === "/" ? a / b : sign === "%" ? a % b : a * b };
      this.counted = true;
    }
    return left;
  }

  private signed(): Value {
    const sign = this.take("+", "-");
    if (!sign) {
      return this.power();
    }
    const { value, percent } = this.signed();
    return { value: sign === "-" ? -value : value, percent };
  }

  private power(): Value {
    const base = this.percentage();
    if (!this.take("^")) {
      return base;
    }
    this.counted = true;
    return { value: this.plain(base) ** this.plain(this.signed()) };
  }

  private percentage(): Value {
    const value = this.atom();
    const next = this.tokens[this.at + 1];
    // "10 % 3" is a remainder; before anything that is not a number the sign means percent.
    if (this.tokens[this.at] === "%" && typeof next !== "number" && next !== "(") {
      this.at += 1;
      this.counted = true;
      return { value: this.plain(value), percent: true };
    }
    return value;
  }

  private atom(): Value {
    if (this.take("(")) {
      const inside = this.sum();
      return this.take(")") ? inside : { value: NaN };
    }
    const token = this.tokens[this.at];
    if (typeof token !== "number") {
      return { value: NaN };
    }
    this.at += 1;
    return { value: token };
  }
}

function calculate(text: string): { value: number; counted: boolean } | null {
  const tokens = tokenize(text);
  if (!tokens?.length) {
    return null;
  }
  const parser = new Parser(tokens);
  const value = parser.parse();
  return value === null || !Number.isFinite(value) ? null : { value, counted: parser.counted };
}

/** 12 significant digits hide the noise of binary fractions (0.1 + 0.2). */
function show(value: number, digits = 12): string {
  if (Number.isSafeInteger(value)) {
    return String(value === 0 ? 0 : value);
  }
  if (Math.abs(value) > Number.MAX_SAFE_INTEGER) {
    // Written this way, the digits that are not exact are not there.
    return value.toExponential(digits - 1).replace(/\.?0+e/, "e").replace("e+", "e");
  }
  return String(Number(value.toPrecision(digits)));
}

// --- units ---------------------------------------------------------------------------------------------------

type Kind = "length" | "mass" | "data" | "time" | "temperature";
/** Name shown, kind, size in the base unit of the kind, other ways to write it. */
const UNITS: Array<[name: string, kind: Kind, size: number, others: string]> = [
  ["mm", "length", 0.001, "milimetr milimetry milimetrów millimeter millimeters"],
  ["cm", "length", 0.01, "centymetr centymetry centymetrów centimeter centimeters"],
  ["m", "length", 1, "metr metry metrów meter meters"],
  ["km", "length", 1000, "kilometr kilometry kilometrów kilometer kilometers"],
  ["in", "length", 0.0254, "\" ″ cal cale cali inch inches"],
  ["ft", "length", 0.3048, "' ′ stopa stopy stóp foot feet"],
  ["g", "mass", 1, "gram gramy gramów grams"],
  ["kg", "mass", 1000, "kilogram kilogramy kilogramów kilograms"],
  ["lb", "mass", 453.59237, "lbs funt funty funtów pound pounds"],
  ["B", "data", 1, "bajt bajty bajtów byte bytes"],
  ["KB", "data", 1024, "kib"],
  ["MB", "data", 1024 ** 2, "mib"],
  ["GB", "data", 1024 ** 3, "gib"],
  ["TB", "data", 1024 ** 4, "tib"],
  ["s", "time", 1, "sek sekunda sekundy sekund sec second seconds"],
  ["min", "time", 60, "minuta minuty minut minute minutes"],
  ["h", "time", 3600, "godz godzina godziny godzin hr hour hours"],
  ["°C", "temperature", 1, "c celsius"],
  ["°F", "temperature", 1, "f fahrenheit"],
  ["K", "temperature", 1, "kelvin"],
];
const UNIT_OF = new Map(
  UNITS.flatMap((unit) => [unit[0], ...unit[3].split(" ")].map((word) => [word.toLowerCase(), unit] as const))
);
const TO_KELVIN: Record<string, (value: number) => number> = {
  "°C": (value) => value + 273.15,
  "°F": (value) => ((value + 459.67) * 5) / 9,
  K: (value) => value,
};
const FROM_KELVIN: Record<string, (value: number) => number> = {
  "°C": (value) => value - 273.15,
  "°F": (value) => (value * 9) / 5 - 459.67,
  K: (value) => value,
};
const CONVERSION = /^(.*[\d)])\s*([\p{L}°"'″′]+)\s*(?:\s(?:to|in|na|do|w)\s|->|→|=)\s*([\p{L}°"'″′]+)$/iu;

function convert(text: string): InstantAnswer | null {
  const [, amount, fromWord, toWord] = CONVERSION.exec(text) ?? [];
  const from = UNIT_OF.get(fromWord?.toLowerCase());
  const to = UNIT_OF.get(toWord?.toLowerCase());
  const known = from && to && from[1] === to[1] ? calculate(amount) : null;
  if (!known || !from || !to) {
    return null;
  }
  let result = (known.value * from[2]) / to[2];
  if (from[1] === "temperature") {
    const kelvin = TO_KELVIN[from[0]](known.value);
    if (kelvin < -1e-9) {
      return null; // colder than absolute zero
    }
    result = FROM_KELVIN[to[0]](kelvin);
  }
  return Number.isFinite(result)
    ? { id: "unit", value: `${show(result, 8)} ${to[0]}`, hint: `${show(known.value)} ${from[0]} → ${to[0]}` }
    : null;
}

// --- colors --------------------------------------------------------------------------------------------------

const COLOR_FUNCTION = /^(rgb|hsl)\(\s*(\d{1,3})(?:\s*,\s*|\s+)(\d{1,3})(%?)(?:\s*,\s*|\s+)(\d{1,3})(%?)\s*\)$/i;

function readColor(text: string): { rgb: Rgb; format: string } | null {
  if (text.startsWith("#")) {
    const rgb = hexToRgb(text);
    return rgb && { rgb, format: "HEX" };
  }
  const match = COLOR_FUNCTION.exec(text);
  if (!match) {
    return null;
  }
  const [first, second, third] = [match[2], match[3], match[5]].map(Number);
  if (match[1].toLowerCase() === "rgb") {
    const fits = !match[4] && !match[6] && Math.max(first, second, third) <= 255;
    return fits ? { rgb: [first, second, third], format: "RGB" } : null;
  }
  return first <= 360 && second <= 100 && third <= 100 ? { rgb: hslToRgb(first % 360, second, third), format: "HSL" } : null;
}

function colorAnswers(text: string): InstantAnswer[] {
  const color = readColor(text);
  if (!color) {
    return [];
  }
  const swatch = rgbToHex(color.rgb);
  const formats = [["HEX", swatch], ["RGB", rgbText(color.rgb)], ["HSL", hslText(color.rgb)]];
  return formats
    .filter(([format]) => format !== color.format)
    .map(([format, value]) => ({ id: `color-${format}`, value, hint: `${color.format} → ${format}`, swatch }));
}

// --- everything together -------------------------------------------------------------------------------------

/** Dates and telephone numbers look like subtraction, but nobody wants them counted. */
const NOT_ARITHMETIC = /^(?:\d{4}([-/])\d{1,2}\1\d{1,2}|\d{1,2}([-/])\d{1,2}\2\d{4}|\d{2,4}(?:-\d{2,4}){2,}|\d{1,2}:\d{2}(?::\d{2})?)$/;

/**
 * Result of a calculation, a conversion or a color; an empty list for ordinary text. A comma is a decimal sign, as in
 * Polish, and then the result has one too; in English `1,234,567` groups thousands.
 */
export function instantAnswers(input: string, language: "pl" | "en" = "pl"): InstantAnswer[] {
  const text = input.trim().replace(/\s+/g, " ");
  if (!text || text.length > MAX_CHARS || NOT_ARITHMETIC.test(text)) {
    return [];
  }
  const colors = colorAnswers(text);
  if (colors.length > 0) {
    return colors;
  }
  const grouped = language === "en" ? text.replace(/\d{1,3}(?:,\d{3})+(?![\d,])/g, (number) => number.replaceAll(",", "")) : text;
  const comma = /\d,\d/.test(grouped);
  const plain = grouped.replace(/(?<=\d),(?=\d)/g, ".");
  const local = (value: string) => (comma ? value.replace(".", ",") : value);

  const converted = convert(plain);
  if (converted) {
    return [{ ...converted, value: local(converted.value), hint: local(converted.hint) }];
  }
  const result = calculate(plain.replace(/\s*=$/, ""));
  return result?.counted ? [{ id: "math", value: local(show(result.value)), hint: text }] : [];
}
