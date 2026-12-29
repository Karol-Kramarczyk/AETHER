import { useState } from "react";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

type Kind = "text" | "wifi" | "vcard" | "ean13";

interface Code {
  payload: string;
  rows: string[];
  summary: string;
}

const KINDS: Array<{ id: Kind; label: string }> = [
  { id: "text", label: "URL lub tekst" },
  { id: "wifi", label: "Wi-Fi" },
  { id: "vcard", label: "Wizytówka" },
  { id: "ean13", label: "EAN-13" },
];
const EMPTY = { content: "", ssid: "", password: "", security: "WPA", name: "", phone: "", email: "", organization: "", url: "" };
const QUIET = 4;

/** A QR code has many rows; a barcode has one, drawn tall. */
function size(rows: string[]) {
  const width = rows[0].length + 2 * QUIET;
  return { width, height: rows.length === 1 ? Math.round(width * 0.45) : rows.length + 2 * QUIET, tall: rows.length === 1 };
}

export function codeSvg(rows: string[]): string {
  const { width, height, tall } = size(rows);
  let path = "";
  rows.forEach((row, y) => {
    for (const run of row.matchAll(/1+/g)) {
      const barHeight = tall ? height - 2 * QUIET : 1;
      path += `M${run.index + QUIET} ${y + QUIET}h${run[0].length}v${barHeight}h-${run[0].length}z`;
    }
  });
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" shape-rendering="crispEdges"><rect width="${width}" height="${height}" fill="#fff"/><path d="${path}" fill="#000"/></svg>`;
}

function codePng(rows: string[]): Promise<Blob | null> {
  const { width, height, tall } = size(rows);
  const scale = Math.max(4, Math.ceil(480 / width));
  const canvas = document.createElement("canvas");
  canvas.width = width * scale;
  canvas.height = height * scale;
  const context = canvas.getContext("2d")!;
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#000";
  rows.forEach((row, y) =>
    [...row].forEach((cell, x) => {
      if (cell === "1") {
        context.fillRect((x + QUIET) * scale, (y + QUIET) * scale, scale, (tall ? height - 2 * QUIET : 1) * scale);
      }
    })
  );
  return new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
}

export function QrPanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [kind, setKind] = useState<Kind>("text");
  const [fields, setFields] = useState(EMPTY);
  const [level, setLevel] = useState("M");
  const [code, setCode] = useState<Code | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const field = (name: keyof typeof EMPTY, label: string, options: { required?: boolean; type?: string } = {}) => (
    <input
      aria-label={label}
      placeholder={label}
      autoComplete="off"
      type={options.type ?? "text"}
      required={options.required}
      value={fields[name]}
      onChange={(e) => {
        setFields({ ...fields, [name]: e.target.value });
        setCode(null);
      }}
      className={`${FIELD} w-full`}
    />
  );

  const make = async () => {
    setMessage(null);
    const { content, ssid, password, security, name, phone, email, organization, url } = fields;
    setCode(
      kind === "wifi"
        ? await run<Code>("wifi", { ssid, password, security, level })
        : kind === "vcard"
          ? await run<Code>("vcard", { name, phone, email, organization, url, level })
          : await run<Code>("encode", { content, code: kind === "ean13" ? "ean13" : "qr", level })
    );
  };
  const save = async () => {
    const saved = await run<{ summary: string }>("save", {
      content: code!.payload,
      code: kind === "ean13" ? "ean13" : "qr",
      level,
    });
    setMessage(saved?.summary ?? null);
  };
  const copy = async (format: "png" | "svg") => {
    try {
      if (format === "svg") {
        await navigator.clipboard.writeText(codeSvg(code!.rows));
      } else {
        const blob = await codePng(code!.rows);
        await navigator.clipboard.write([new ClipboardItem({ "image/png": blob! })]);
      }
      setMessage(`Skopiowano ${format.toUpperCase()}.`);
    } catch {
      setMessage("Nie udało się skopiować.");
    }
  };

  return (
    <div data-testid="qr-panel" className="space-y-4">
      <div role="tablist" aria-label="Rodzaj kodu" className="flex flex-wrap gap-1">
        {KINDS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={item.id === kind}
            onClick={() => {
              setKind(item.id);
              setFields(EMPTY);
              setCode(null);
              setMessage(null);
            }}
            className={`rounded-lg px-2.5 py-1.5 ${
              item.id === kind ? "bg-white/10 text-white" : "text-[#F2F2F5]/60 hover:bg-white/5"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          void make();
        }}
      >
        {kind === "text" && field("content", "Adres URL albo tekst", { required: true })}
        {kind === "ean13" && field("content", "12 lub 13 cyfr", { required: true })}
        {kind === "wifi" && (
          <>
            {field("ssid", "Nazwa sieci", { required: true })}
            {field("password", "Hasło (puste dla sieci otwartej)", { type: "password" })}
            <select
              aria-label="Zabezpieczenie"
              value={fields.security}
              onChange={(e) => setFields({ ...fields, security: e.target.value })}
              className={FIELD}
            >
              <option value="WPA">WPA / WPA2 / WPA3</option>
              <option value="WEP">WEP</option>
            </select>
            <p className="rounded-lg bg-[#E5A93C]/12 px-3 py-2 text-[#F2C97D]">
              Hasło jest tylko w pamięci i nie zostanie zapisane. Każdy, kto zeskanuje kod, je pozna.
            </p>
          </>
        )}
        {kind === "vcard" && (
          <div className="grid gap-2 sm:grid-cols-2">
            {field("name", "Imię i nazwisko", { required: true })}
            {field("organization", "Firma")}
            {field("phone", "Telefon")}
            {field("email", "E-mail")}
            {field("url", "Strona")}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          {kind !== "ean13" && (
            <select
              aria-label="Korekcja błędów"
              value={level}
              onChange={(e) => {
                setLevel(e.target.value);
                setCode(null);
              }}
              className={FIELD}
            >
              <option value="L">Korekcja 7%</option>
              <option value="M">Korekcja 15%</option>
              <option value="Q">Korekcja 25%</option>
              <option value="H">Korekcja 30%</option>
            </select>
          )}
          <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
            Utwórz kod
          </button>
        </div>
      </form>
      {error && <Notice>{error}</Notice>}
      {code && (
        <div className="space-y-3">
          <img
            data-testid="qr-code"
            alt={kind === "wifi" ? `Kod Wi-Fi dla sieci ${fields.ssid}` : code.summary}
            src={`data:image/svg+xml;utf8,${encodeURIComponent(codeSvg(code.rows))}`}
            className="w-56 rounded-lg"
          />
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => void copy("png")} className={SECONDARY_BUTTON}>
              Kopiuj PNG
            </button>
            <button type="button" onClick={() => void copy("svg")} className={SECONDARY_BUTTON}>
              Kopiuj SVG
            </button>
            {kind !== "wifi" && (
              <button type="button" disabled={busy} onClick={() => void save()} className={SECONDARY_BUTTON}>
                Zapisz SVG i PNG
              </button>
            )}
          </div>
        </div>
      )}
      {message && <Notice tone="info">{message}</Notice>}
    </div>
  );
}
