import { useCallback, useEffect, useState } from "react";
import { FIELD, PRIMARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface Tables {
  databases: string[];
  tables: Array<{ name: string; kind: string; sql: string | null; columns: Array<{ name: string; type: string; key: boolean }> }>;
  summary: string;
}

interface QueryResult {
  columns: string[];
  rows: unknown[][];
  truncated: boolean;
  ms: number;
  summary: string;
}

const fileName = (path: string) => path.split(/[\\/]/).pop() ?? path;

export function SqlitePanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [data, setData] = useState<Tables | null>(null);
  const [database, setDatabase] = useState("");
  const [sql, setSql] = useState("");
  const [result, setResult] = useState<QueryResult | null>(null);

  const open = useCallback(
    async (path: string) => {
      setDatabase(path);
      setResult(null);
      const next = await run<Tables>("tables", path ? { database: path } : {});
      if (next) {
        setData(next);
      }
      return next;
    },
    [run]
  );
  useEffect(() => {
    void open("").then((next) => next?.databases[0] && void open(next.databases[0]));
  }, [open]);

  const execute = async (text: string) => {
    setResult(null);
    setResult(await run<QueryResult>("query", { database, sql: text }));
  };

  return (
    <div data-testid="sqlite-panel" className="space-y-4">
      {data && data.databases.length === 0 && <Notice tone="info">{data.summary}</Notice>}
      {data && data.databases.length > 0 && (
        <select aria-label="Baza danych" value={database} onChange={(e) => void open(e.target.value)} className={`${FIELD} w-full`}>
          {data.databases.map((path) => (
            <option key={path} value={path}>
              {fileName(path)} — {path}
            </option>
          ))}
        </select>
      )}
      {error && <Notice>{error}</Notice>}
      {database && data && (
        <>
          <ul aria-label="Tabele" className="max-h-64 space-y-1 overflow-y-auto">
            {data.tables.map((table) => (
              <li key={table.name}>
                <details className="rounded-lg bg-white/4 px-3 py-2">
                  <summary className="cursor-pointer">
                    <span className="font-medium">{table.name}</span>{" "}
                    <span className="text-[#F2F2F5]/55">
                      {table.kind === "view" ? "widok" : "tabela"} · kolumn: {table.columns.length}
                    </span>
                  </summary>
                  <ul className="mt-2 grid gap-x-4 gap-y-0.5 font-mono text-[11px] text-[#F2F2F5]/75 sm:grid-cols-2">
                    {table.columns.map((column) => (
                      <li key={column.name}>
                        {column.name} <span className="text-[#F2F2F5]/45">{column.type}</span>
                        {column.key && <span className="text-accent-text"> klucz</span>}
                      </li>
                    ))}
                  </ul>
                  {table.sql && (
                    <pre className="mt-2 max-h-32 overflow-auto rounded-md bg-[#0B0C10] p-2 font-mono text-[11px] whitespace-pre-wrap select-text">
                      {table.sql}
                    </pre>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      const text = `SELECT * FROM "${table.name.replace(/"/g, '""')}" LIMIT 50`;
                      setSql(text);
                      void execute(text);
                    }}
                    className="mt-2 text-accent-text hover:text-white"
                  >
                    Pokaż 50 wierszy
                  </button>
                </details>
              </li>
            ))}
          </ul>
          <form
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              void execute(sql);
            }}
          >
            <textarea
              aria-label="Zapytanie SELECT"
              required
              rows={4}
              spellCheck={false}
              value={sql}
              placeholder="SELECT …"
              onChange={(e) => setSql(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && e.ctrlKey) {
                  e.currentTarget.form?.requestSubmit();
                }
              }}
              className={`${FIELD} w-full font-mono`}
            />
            <div className="flex items-center justify-between gap-3">
              <span className="text-[11px] text-[#F2F2F5]/50">Tylko odczyt: zapis i zmiany są zablokowane.</span>
              <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
                Wykonaj
              </button>
            </div>
          </form>
        </>
      )}
      {result && (
        <div className="space-y-1.5">
          <p className="text-[#F2F2F5]/60 tabular-nums">
            {result.summary} {result.ms} ms.
          </p>
          <div className="max-h-80 overflow-auto rounded-lg bg-white/4">
            <table data-testid="sqlite-result" className="w-full text-left font-mono text-[11px]">
              <thead className="sticky top-0 bg-[#17181E] text-[#F2F2F5]/60">
                <tr>
                  {result.columns.map((name, index) => (
                    <th key={index} className="px-2.5 py-1.5 font-normal whitespace-nowrap">
                      {name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-white/6">
                {result.rows.map((row, index) => (
                  <tr key={index}>
                    {row.map((cell, column) => (
                      <td key={column} className="max-w-72 px-2.5 py-1 break-words select-text">
                        {cell === null ? <span className="text-[#F2F2F5]/40">NULL</span> : String(cell)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
