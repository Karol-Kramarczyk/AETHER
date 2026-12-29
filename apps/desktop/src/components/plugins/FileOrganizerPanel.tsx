import { useCallback, useEffect, useState } from "react";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface Preview {
  folders: string[];
  plan: string | null;
  undo?: { ref: string; count: number; folder: string } | null;
  moves?: Array<{ name: string; to: string; size: number }>;
  groups?: Array<{ name: string; count: number }>;
  duplicates?: string[][];
  duplicates_complete?: boolean;
  skipped?: number;
  summary: string;
}

const size = (bytes: number) =>
  bytes < 1024 * 1024 ? `${Math.ceil(bytes / 1024)} KB` : `${(bytes / 1024 / 1024).toFixed(1).replace(".", ",")} MB`;

export function FileOrganizerPanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [start, setStart] = useState<Preview | null>(null);
  const [folder, setFolder] = useState("");
  const [by, setBy] = useState("type");
  const [collect, setCollect] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);

  const load = useCallback(async () => {
    const next = await run<Preview>("preview");
    if (next) {
      setStart(next);
      setFolder((prev) => prev || (next.folders[0] ?? ""));
    }
  }, [run]);
  useEffect(() => void load(), [load]);

  // A preview made with other choices must not be carried out.
  const choose = (change: () => void) => {
    change();
    setPreview(null);
  };

  return (
    <div data-testid="file-organizer-panel" className="space-y-4">
      {start?.folders.length === 0 && <Notice tone="info">{start.summary}</Notice>}
      {start?.undo && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-white/6 px-3 py-2">
          <span>
            Ostatnio przeniesione pliki: {start.undo.count}, folder <span className="break-all">{start.undo.folder}</span>.
          </span>
          <button
            type="button"
            disabled={busy}
            onClick={() => void run("undo", { ref: start.undo!.ref })}
            className={SECONDARY_BUTTON}
          >
            Cofnij (zgoda R2)
          </button>
        </div>
      )}
      {start && start.folders.length > 0 && (
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void run<Preview>("preview", { folder, by, collect_duplicates: collect }).then((next) => next && setPreview(next));
          }}
        >
          <select
            aria-label="Folder"
            value={folder}
            onChange={(e) => choose(() => setFolder(e.target.value))}
            className={`${FIELD} min-w-48 flex-1`}
          >
            {start.folders.map((path) => (
              <option key={path}>{path}</option>
            ))}
          </select>
          <select aria-label="Podział" value={by} onChange={(e) => choose(() => setBy(e.target.value))} className={FIELD}>
            <option value="type">według typu</option>
            <option value="date">według miesiąca</option>
          </select>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={collect}
              onChange={(e) => choose(() => setCollect(e.target.checked))}
              className="h-4 w-4 accent-accent"
            />
            duplikaty osobno
          </label>
          <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
            Pokaż podgląd
          </button>
        </form>
      )}
      {error && <Notice>{error}</Notice>}
      {preview && (
        <div className="space-y-3">
          <p className="font-medium">{preview.summary}</p>
          {(preview.groups?.length ?? 0) > 0 && (
            <ul className="flex flex-wrap gap-1.5">
              {preview.groups!.map((group) => (
                <li key={group.name} className="rounded-md bg-white/6 px-2 py-1 tabular-nums">
                  {group.name} · {group.count}
                </li>
              ))}
            </ul>
          )}
          {(preview.moves?.length ?? 0) > 0 && (
            <ul aria-label="Planowane przeniesienia" className="max-h-64 space-y-1 overflow-y-auto rounded-lg bg-white/4 p-3">
              {preview.moves!.map((move) => (
                <li key={move.name} className="flex justify-between gap-3">
                  <span className="min-w-0 truncate">{move.name}</span>
                  <span className="shrink-0 text-[#F2F2F5]/60 tabular-nums">
                    → {move.to} · {size(move.size)}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {(preview.duplicates?.length ?? 0) > 0 && (
            <details>
              <summary className="cursor-pointer text-[#F2F2F5]/75">
                Grupy jednakowych plików: {preview.duplicates!.length}
                {preview.duplicates_complete === false && " (sprawdzono tylko część)"}
              </summary>
              <ul className="mt-1.5 space-y-1 text-[#F2F2F5]/70">
                {preview.duplicates!.map((names) => (
                  <li key={names.join()}>{names.join(" = ")}</li>
                ))}
              </ul>
            </details>
          )}
          {preview.plan && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void run("move", { ref: preview.plan })}
              className={PRIMARY_BUTTON}
            >
              Przenieś pliki (zgoda R2)
            </button>
          )}
        </div>
      )}
      <p className="text-[11px] text-[#F2F2F5]/50">
        Nic nie jest usuwane ani nadpisywane. Ostatnie przeniesienie można cofnąć do zamknięcia AETHER-a.
      </p>
    </div>
  );
}
