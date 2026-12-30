import { useCallback, useEffect, useState } from "react";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface FoundFile {
  id: number;
  name: string;
  folder: string;
  modified: string;
}
interface Scan {
  folders: string[];
  scan: string | null;
  folder?: string;
  groups?: Array<{ size: number; files: FoundFile[] }>;
  found?: number;
  complete?: boolean;
  skipped?: number;
  undo?: { ref: string; count: number; folder: string } | null;
  summary: string;
}

export function showSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  const megabytes = bytes / 1024 / 1024;
  if (megabytes < 1) {
    return `${Math.round(bytes / 1024)} KB`;
  }
  return megabytes < 1024
    ? `${megabytes.toFixed(1).replace(".", ",")} MB`
    : `${(megabytes / 1024).toFixed(1).replace(".", ",")} GB`;
}

export function DuplicatesPanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [start, setStart] = useState<Scan | null>(null);
  const [folder, setFolder] = useState("");
  const [scan, setScan] = useState<Scan | null>(null);
  const [picked, setPicked] = useState<ReadonlySet<number>>(new Set());

  const load = useCallback(async () => {
    const next = await run<Scan>("scan");
    if (next) {
      setStart(next);
      setFolder((prev) => prev || (next.folders[0] ?? ""));
    }
  }, [run]);
  useEffect(() => void load(), [load]);

  const search = async () => {
    setScan(null);
    setPicked(new Set());
    const next = await run<Scan>("scan", { folder });
    if (next) {
      setScan(next);
    }
  };

  const groups = scan?.groups ?? [];
  const toggle = (files: FoundFile[], id: number) =>
    setPicked((prev) => {
      const next = new Set(prev);
      if (!next.delete(id) && files.filter((file) => next.has(file.id)).length < files.length - 1) {
        next.add(id);
      }
      return next;
    });
  const gain = groups.reduce((sum, group) => sum + group.size * group.files.filter((file) => picked.has(file.id)).length, 0);
  const undo = (scan ?? start)?.undo;

  return (
    <div data-testid="duplicates-panel" className="space-y-4">
      {start?.folders.length === 0 && <Notice tone="info">{start.summary}</Notice>}
      {undo && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-tint/6 px-3 py-2">
          <span>W kwarantannie z ostatniego przeniesienia: {undo.count}</span>
          <button
            type="button"
            disabled={busy}
            onClick={() => void run("undo", { ref: undo.ref })}
            className={SECONDARY_BUTTON}
          >
            Przywróć (zgoda R2)
          </button>
        </div>
      )}
      {start && start.folders.length > 0 && (
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void search();
          }}
        >
          <select
            aria-label="Folder"
            value={folder}
            onChange={(e) => {
              setFolder(e.target.value);
              setScan(null);
            }}
            className={`${FIELD} min-w-0 flex-1`}
          >
            {start.folders.map((path) => (
              <option key={path}>{path}</option>
            ))}
          </select>
          <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
            {busy && !scan ? "Szukam…" : "Szukaj duplikatów"}
          </button>
        </form>
      )}
      {error && <Notice>{error}</Notice>}
      {scan && (
        <div className="space-y-3">
          <p role="status" className="font-medium">
            {scan.summary}
          </p>
          {scan.complete === false && (
            <Notice tone="info">Sprawdzono tylko część plików, bo folder jest bardzo duży. Wybierz mniejszy.</Notice>
          )}
          {(scan.found ?? 0) > groups.length && (
            <p className="text-muted">Pokazano {groups.length} grup, które zajmują najwięcej miejsca.</p>
          )}
          {groups.length > 0 && (
            <>
              <button
                type="button"
                onClick={() => setPicked(new Set(groups.flatMap((group) => group.files.slice(1).map((file) => file.id))))}
                className={SECONDARY_BUTTON}
              >
                Zaznacz nowsze kopie
              </button>
              <ul className="max-h-80 space-y-2 overflow-y-auto">
                {groups.map((group) => (
                  <li key={group.files[0].id} className="rounded-lg bg-tint/4 p-3">
                    <p className="mb-1.5 text-muted tabular-nums">
                      {group.files.length} × {showSize(group.size)}
                    </p>
                    <ul className="space-y-1">
                      {group.files.map((file) => (
                        <li key={file.id}>
                          <label className="flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={picked.has(file.id)}
                              onChange={() => toggle(group.files, file.id)}
                              className="h-4 w-4 shrink-0 accent-accent"
                            />
                            <span className="min-w-0 flex-1 truncate" title={`${file.folder}\\${file.name}`}>
                              {file.name}
                              <span className="text-muted">{file.folder === "." ? "" : ` · ${file.folder}`}</span>
                            </span>
                            <span className="shrink-0 text-muted tabular-nums">
                              {picked.has(file.id) ? "do kwarantanny" : file.modified.slice(0, 10)}
                            </span>
                          </label>
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ul>
              <button
                type="button"
                disabled={busy || picked.size === 0}
                onClick={() => void run("quarantine", { ref: scan.scan, picked: [...picked].sort((a, b) => a - b).join(",") })}
                className={PRIMARY_BUTTON}
              >
                Przenieś {picked.size} ({showSize(gain)}) do kwarantanny (zgoda R2)
              </button>
            </>
          )}
        </div>
      )}
      <p className="text-[11px] text-muted">
        Z każdej grupy zawsze zostaje jeden plik. Kwarantanna to podfolder „Kwarantanna AETHER”; miejsce odzyskasz, gdy po
        sprawdzeniu usuniesz go samodzielnie.
      </p>
    </div>
  );
}
