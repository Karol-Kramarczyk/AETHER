import { useCallback, useEffect, useRef, useState } from "react";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface Status {
  repositories: string[];
  repository?: string;
  branch?: string;
  status?: string[];
  staged?: Array<{ name: string; added: number; removed: number; private: boolean }>;
  summary: string;
}
interface Description {
  job?: string;
  description: string;
  source: string | null;
  left_out: number;
  proposals: Array<{ message: string; command: string }>;
}

const CHECK_MS = 3000;

export function ScribePanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [repositories, setRepositories] = useState<string[] | null>(null);
  const [repository, setRepository] = useState("");
  const [status, setStatus] = useState<Status | null>(null);
  const [description, setDescription] = useState<Description | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [writing, setWriting] = useState(false);
  // A newer choice or a closed panel makes an answer that is still on its way out of date.
  const turn = useRef(0);
  useEffect(() => () => void (turn.current += 1), []);

  const open = useCallback(
    async (path: string) => {
      turn.current += 1;
      setWriting(false);
      setRepository(path);
      setDescription(null);
      setStatus(null);
      const next = await run<Status>("status", { repository: path });
      if (next) {
        setStatus(next);
      }
    },
    [run]
  );
  useEffect(() => {
    void run<Status>("status").then((next) => {
      if (next) {
        setRepositories(next.repositories);
        if (next.repositories[0]) {
          void open(next.repositories[0]);
        }
      }
    });
  }, [run, open]);

  const describe = async () => {
    setCopied(null);
    const next = await run<Description>("describe", { repository });
    if (!next) {
      return;
    }
    setDescription(next);
    const mine = (turn.current += 1);
    setWriting(Boolean(next.job));
    while (next.job) {
      await new Promise((resolve) => setTimeout(resolve, CHECK_MS));
      if (turn.current !== mine) {
        return;
      }
      const answer = await run<Description & { ready: boolean }>("result", { ref: next.job });
      if (turn.current !== mine) {
        return;
      }
      if (!answer || answer.ready) {
        if (answer) {
          setDescription(answer);
        }
        setWriting(false);
        return;
      }
    }
  };
  const copy = async (command: string) => {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(command);
    } catch {
      setCopied("");
    }
  };
  const staged = status?.staged ?? [];

  return (
    <div data-testid="scribe-panel" className="space-y-4">
      {repositories?.length === 0 && <Notice tone="info">Najpierw dodaj repozytorium w ustawieniach wtyczki.</Notice>}
      {repositories && repositories.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Repozytorium"
            value={repository}
            onChange={(e) => void open(e.target.value)}
            className={`${FIELD} min-w-0 flex-1`}
          >
            {repositories.map((path) => (
              <option key={path}>{path}</option>
            ))}
          </select>
          <button type="button" disabled={busy} onClick={() => void open(repository)} className={SECONDARY_BUTTON}>
            Odśwież
          </button>
        </div>
      )}
      {error && <Notice>{error}</Notice>}
      {status && (
        <div className="space-y-2 rounded-lg bg-tint/4 p-3">
          <p className="font-medium">{status.branch}</p>
          <p className="text-muted">{status.summary}</p>
          {staged.length > 0 ? (
            <ul aria-label="Przygotowane pliki" className="max-h-40 space-y-1 overflow-y-auto">
              {staged.map((file) => (
                <li key={file.name} className="flex justify-between gap-3">
                  <span className="min-w-0 truncate" title={file.name}>
                    {file.name}
                  </span>
                  <span className="shrink-0 text-muted tabular-nums">
                    {file.private ? "pominięty: może zawierać sekrety" : `+${file.added} −${file.removed}`}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-fg/75">Brak przygotowanych zmian. Dodaj pliki poleceniem git add, a potem odśwież.</p>
          )}
          {(status.status?.length ?? 0) > 0 && (
            <details>
              <summary className="cursor-pointer text-fg/75">Wszystkie zmiany</summary>
              <pre className="mt-1.5 max-h-40 overflow-auto font-mono text-[11px]">{status.status!.join("\n")}</pre>
            </details>
          )}
        </div>
      )}
      {staged.length > 0 && (
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={busy || writing} onClick={() => void describe()} className={PRIMARY_BUTTON}>
            {writing ? "Model pisze…" : "Opisz zmiany"}
          </button>
          <button
            type="button"
            disabled={busy}
            title="Wysyła zamaskowane zmiany do Google Gemini"
            onClick={() => void run("describe_cloud", { repository })}
            className={SECONDARY_BUTTON}
          >
            Przez Gemini (zgoda R2)
          </button>
        </div>
      )}
      {description && (
        <div className="space-y-3" data-testid="scribe-result">
          <p className="leading-relaxed">{description.description}</p>
          <ul className="space-y-2">
            {description.proposals.map(({ message, command }) => (
              <li key={command} className="flex items-center gap-3 rounded-lg bg-tint/6 px-3 py-2">
                <code className="min-w-0 flex-1 font-mono text-[11px] break-words">{message}</code>
                <button
                  type="button"
                  aria-label={`Kopiuj: ${message}`}
                  title={command}
                  onClick={() => void copy(command)}
                  className={SECONDARY_BUTTON}
                >
                  {copied === command ? "Skopiowano" : "Kopiuj"}
                </button>
              </li>
            ))}
          </ul>
          {copied === "" && <Notice>Nie udało się skopiować do schowka.</Notice>}
          <p className="text-[11px] text-muted">
            {writing
              ? "To propozycje z nazw plików. Lokalny model przygotowuje dokładniejszy opis, zwykle do minuty."
              : description.source
              ? `Opis przygotował lokalny model ${description.source}. Sprawdź go przed użyciem.`
              : "Ollama nie odpowiedziała, więc opis powstał z nazw plików i liczby wierszy."}
            {description.left_out > 0 && ` Pominięte pliki z sekretami: ${description.left_out}.`}
          </p>
        </div>
      )}
      <p className="text-[11px] text-muted">Wtyczka tylko czyta repozytorium. Commit wykonujesz samodzielnie.</p>
    </div>
  );
}
