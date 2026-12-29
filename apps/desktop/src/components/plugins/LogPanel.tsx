import { useCallback, useEffect, useState } from "react";
import { FIELD } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface Tail {
  files: string[];
  lines: Array<{ level: string; text: string }>;
  matched?: number;
  read?: number;
  errors_in_window?: number;
  warnings_in_window?: number;
  window_from_dates?: boolean;
  summary: string;
}

const LEVEL_COLOR: Record<string, string> = {
  DEBUG: "text-[#F2F2F5]/45",
  INFO: "text-[#9CC4EC]",
  WARN: "text-[#F2C97D]",
  ERROR: "text-[#F4A6B0]",
};
const FOLLOW_MS = 3000;
const TYPING_MS = 250;
const MINUTES = 60;

export function LogPanel(props: PluginPanelProps) {
  const { run, error } = usePluginTool(props);
  const [files, setFiles] = useState<string[] | null>(null);
  const [file, setFile] = useState("");
  const [text, setText] = useState("");
  const [regex, setRegex] = useState(false);
  const [level, setLevel] = useState("");
  const [follow, setFollow] = useState(false);
  const [tail, setTail] = useState<Tail | null>(null);
  const [empty, setEmpty] = useState("");

  useEffect(
    () =>
      void run<Tail>("tail").then((found) => {
        if (found) {
          setFiles(found.files);
          setEmpty(found.summary);
          setFile(found.files[0] ?? "");
        }
      }),
    [run]
  );

  const read = useCallback(
    () => run<Tail>("tail", { file, text, regex, level, minutes: MINUTES }),
    [file, level, regex, run, text]
  );
  useEffect(() => {
    if (!file) {
      return;
    }
    let stale = false;
    let timer: number;
    const load = async () => {
      const found = document.hidden ? null : await read();
      if (stale) {
        return;
      }
      if (found) {
        setTail(found);
      }
      if (follow) {
        timer = window.setTimeout(() => void load(), FOLLOW_MS);
      }
    };
    timer = window.setTimeout(() => void load(), TYPING_MS);
    return () => {
      stale = true;
      window.clearTimeout(timer);
    };
  }, [file, follow, read]);

  if (files?.length === 0) {
    return <Notice tone="info">{empty}</Notice>;
  }
  return (
    <div data-testid="log-panel" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Plik logu" value={file} onChange={(e) => setFile(e.target.value)} className={`${FIELD} min-w-48 flex-1`}>
          {files?.map((path) => (
            <option key={path}>{path}</option>
          ))}
        </select>
        <select aria-label="Poziom" value={level} onChange={(e) => setLevel(e.target.value)} className={FIELD}>
          <option value="">Wszystkie poziomy</option>
          {Object.keys(LEVEL_COLOR).map((name) => (
            <option key={name}>{name}</option>
          ))}
        </select>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <input
          type="search"
          aria-label="Filtr"
          placeholder={regex ? "Wyrażenie regularne…" : "Filtruj wiersze…"}
          value={text}
          onChange={(e) => setText(e.target.value)}
          className={`${FIELD} min-w-40 flex-1 font-mono`}
        />
        <label className="flex items-center gap-1.5">
          <input type="checkbox" checked={regex} onChange={(e) => setRegex(e.target.checked)} className="h-4 w-4 accent-accent" />
          regex
        </label>
        <label className="flex items-center gap-1.5">
          <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} className="h-4 w-4 accent-accent" />
          na bieżąco
        </label>
      </div>
      {error && <Notice>{error}</Notice>}
      {tail && (
        <>
          <p className="text-[#F2F2F5]/65 tabular-nums">
            <span className="text-[#F4A6B0]">Błędy: {tail.errors_in_window ?? 0}</span> ·{" "}
            <span className="text-[#F2C97D]">ostrzeżenia: {tail.warnings_in_window ?? 0}</span>{" "}
            {tail.window_from_dates ? "w ostatniej godzinie" : "w odczytanej części"} · pasuje {tail.matched} z {tail.read} wierszy
          </p>
          <ol
            data-testid="log-lines"
            className="max-h-96 overflow-auto rounded-lg bg-[#0B0C10] p-3 font-mono text-[11px] leading-relaxed select-text"
          >
            {tail.lines.map((line, index) => (
              <li key={index} className={`break-all whitespace-pre-wrap ${LEVEL_COLOR[line.level] ?? "text-[#F2F2F5]/75"}`}>
                {line.text}
              </li>
            ))}
          </ol>
        </>
      )}
      <p className="text-[11px] text-[#F2F2F5]/50">Hasła, klucze i tokeny w logu są zamaskowane.</p>
    </div>
  );
}
