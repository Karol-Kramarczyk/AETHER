import { useState } from "react";
import { FIELD, PRIMARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { CopyButton } from "./ResultView";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface HttpResponse {
  status: number;
  reason: string;
  ms: number;
  headers: Array<{ name: string; value: string }>;
  body: string;
  is_json: boolean;
  content_type: string;
  size: number;
  truncated: boolean;
}

const METHODS = ["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"];
const SAFE = new Set(["GET", "HEAD", "OPTIONS"]);

export function HttpPanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [method, setMethod] = useState("GET");
  const [url, setUrl] = useState("");
  const [headers, setHeaders] = useState("");
  const [body, setBody] = useState("");
  const [response, setResponse] = useState<HttpResponse | null>(null);
  const safe = SAFE.has(method);

  const send = async () => {
    setResponse(null);
    const prepared = await run<{ ref: string; needs_consent: boolean }>("prepare", {
      method,
      url,
      headers,
      ...(safe ? {} : { body }),
    });
    if (prepared) {
      // Requests that change data become a task that waits for R2 consent.
      setResponse(await run<HttpResponse>(prepared.needs_consent ? "send" : "fetch", { ref: prepared.ref }));
    }
  };

  return (
    <div data-testid="http-panel" className="space-y-4">
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        <div className="flex gap-2">
          <select aria-label="Metoda" value={method} onChange={(e) => setMethod(e.target.value)} className={FIELD}>
            {METHODS.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
          <input
            aria-label="Adres"
            type="url"
            required
            placeholder="https://…"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            className={`${FIELD} min-w-0 flex-1 font-mono`}
          />
        </div>
        <textarea
          aria-label="Nagłówki"
          rows={2}
          spellCheck={false}
          placeholder={"Accept: application/json"}
          value={headers}
          onChange={(e) => setHeaders(e.target.value)}
          className={`${FIELD} w-full font-mono`}
        />
        {!safe && (
          <textarea
            aria-label="Treść żądania"
            rows={5}
            spellCheck={false}
            placeholder='{"nazwa": "wartość"}'
            value={body}
            onChange={(e) => setBody(e.target.value)}
            className={`${FIELD} w-full font-mono`}
          />
        )}
        <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
          {busy ? "Czekam…" : safe ? "Pobierz" : "Wyślij (zgoda R2)"}
        </button>
      </form>
      {error && <Notice>{error}</Notice>}
      {response && (
        <div data-testid="http-response" className="space-y-3">
          <p className="font-medium tabular-nums">
            <span className={response.status < 400 ? "text-[#7FDAB3]" : "text-[#F4A6B0]"}>
              {response.status} {response.reason}
            </span>
            <span className="font-normal text-[#F2F2F5]/60">
              {" "}
              · {response.ms} ms · {response.size.toLocaleString("pl-PL")} B
              {response.content_type && ` · ${response.content_type}`}
            </span>
          </p>
          <details>
            <summary className="cursor-pointer text-[#F2F2F5]/70">Nagłówki ({response.headers.length})</summary>
            <dl className="mt-1.5 space-y-0.5 font-mono text-[11px] select-text">
              {response.headers.map((header, index) => (
                <div key={index} className="break-all">
                  <dt className="inline text-[#F2F2F5]/55">{header.name}: </dt>
                  <dd className="inline">{header.value}</dd>
                </div>
              ))}
            </dl>
          </details>
          {response.body && (
            <>
              <pre className="max-h-80 overflow-auto rounded-lg bg-[#0B0C10] p-3 font-mono text-[11px] break-all whitespace-pre-wrap select-text">
                {response.body}
              </pre>
              <div className="flex items-center gap-3">
                <CopyButton key={response.body} text={response.body} />
                {response.truncated && <span className="text-[#F2C97D]">Pokazano początek odpowiedzi.</span>}
              </div>
            </>
          )}
        </div>
      )}
      <p className="text-[11px] text-[#F2F2F5]/50">Wynik GET, HEAD i OPTIONS nie jest zapisywany. Odpowiedź na żądanie po zgodzie R2 zostaje w lokalnej historii zadań, z zamaskowanymi sekretami.</p>
    </div>
  );
}
