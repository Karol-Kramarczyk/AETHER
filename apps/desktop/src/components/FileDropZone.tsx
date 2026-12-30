import { useEffect, useRef, useState } from "react";
import { documentFileError, fileKind, type DropIntent, type FileKind } from "../services/documentFile";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";

const KINDS: Record<FileKind, { label: string; actions: Array<{ intent: DropIntent; label: string }> }> = {
  image: {
    label: "Obraz",
    actions: [
      { intent: "ocr", label: "Odczytaj tekst (/ocr)" },
      { intent: "summarize", label: "Opisz obraz" },
    ],
  },
  code: {
    label: "Kod",
    actions: [
      { intent: "find_bugs", label: "Przegląd kodu" },
      { intent: "explain", label: "Wyjaśnij" },
    ],
  },
  document: {
    label: "Dokument",
    actions: [
      { intent: "summarize", label: "Streść" },
      { intent: "question", label: "Zapytaj o treść" },
      { intent: "index", label: "Indeks /ask-docs" },
    ],
  },
};

/** Before the drop a browser tells only the MIME type, never the name. */
function draggedKind(e: DragEvent): FileKind {
  const type = e.dataTransfer?.items?.[0]?.type ?? "";
  return type.startsWith("image/")
    ? "image"
    : /^text\/(?!plain|markdown|csv)|javascript|typescript|x-python|vnd\.dlna\.mpeg-tts/.test(type)
      ? "code"
      : "document";
}

const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes("Files");

/** One frame for a file dragged anywhere over the window: what it is and what can be done with it. */
export function FileDropZone({
  direct = false,
  onActive,
  onFile,
}: {
  /** The small Orb window has no room for the frame and opens the file at once. */
  direct?: boolean;
  onActive?: (active: boolean) => void;
  onFile: (file: File, intent: DropIntent | null) => void;
}) {
  const [dragged, setDragged] = useState<FileKind | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const callbacks = useRef({ onActive, onFile, direct });
  callbacks.current = { onActive, onFile, direct };

  useEffect(() => {
    const drag = (kind: FileKind | null) => {
      setDragged(kind);
      callbacks.current.onActive?.(kind !== null);
    };
    const onDragOver = (e: DragEvent) => {
      if (hasFiles(e)) {
        e.preventDefault();
        if (e.dataTransfer) {
          e.dataTransfer.dropEffect = "copy";
        }
        setFile(null);
        drag(draggedKind(e));
      }
    };
    const onDragLeave = (e: DragEvent) => {
      if (!e.relatedTarget) {
        drag(null);
      }
    };
    const onDrop = (e: DragEvent) => {
      if (!hasFiles(e)) {
        return;
      }
      // Without this WebView2 would navigate to the dropped file.
      e.preventDefault();
      drag(null);
      const dropped = e.dataTransfer?.files[0];
      if (!dropped) {
        return;
      }
      const chosen = (e.target as Element | null)?.closest?.<HTMLElement>("[data-drop-intent]")?.dataset.dropIntent as
        | DropIntent
        | undefined;
      const fits = KINDS[fileKind(dropped.name)].actions.some((action) => action.intent === chosen);
      if (callbacks.current.direct || (chosen && fits && !documentFileError(dropped))) {
        callbacks.current.onFile(dropped, chosen ?? null);
      } else {
        setFile(dropped);
      }
    };
    window.addEventListener("dragover", onDragOver);
    window.addEventListener("dragleave", onDragLeave);
    window.addEventListener("drop", onDrop);
    return () => {
      window.removeEventListener("dragover", onDragOver);
      window.removeEventListener("dragleave", onDragLeave);
      window.removeEventListener("drop", onDrop);
    };
  }, []);

  const visible = !direct && (dragged !== null || file !== null);
  const close = () => {
    setFile(null);
    setDragged(null);
    onActive?.(false);
  };
  useEscapeLayer(visible, ESC.palette, close);
  if (!visible) {
    return null;
  }
  const kind = KINDS[file ? fileKind(file.name) : dragged!];
  const problem = file && documentFileError(file);
  return (
    <div
      data-testid="file-drop-zone"
      className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/70 p-4"
      onClick={(e) => e.target === e.currentTarget && close()}
    >
      <div
        role="dialog"
        aria-label="Upuszczony plik"
        className="aether-float aether-tile-enter w-full max-w-md space-y-4 rounded-2xl p-6 text-center text-xs text-fg"
      >
        <div>
          <p className="truncate text-sm font-semibold" title={file?.name}>
            {file?.name ?? "Upuść plik"}
          </p>
          <p className="mt-1 text-muted">
            {kind.label}
            {file && ` · ${Math.max(1, file.size / 1024).toLocaleString("pl-PL", { maximumFractionDigits: 0 })} kB`}
          </p>
        </div>
        {problem ? (
          <p role="alert" className="text-danger-text">
            {problem}
          </p>
        ) : (
          <div className="flex flex-wrap justify-center gap-2">
            {kind.actions.map((action) => (
              <button
                key={action.intent}
                type="button"
                data-drop-intent={action.intent}
                onClick={() => {
                  if (file) {
                    close();
                    onFile(file, action.intent);
                  }
                }}
                className="rounded-lg border border-edge-strong bg-tint/6 px-3.5 py-2 font-medium hover:bg-tint/14"
              >
                {action.label}
              </button>
            ))}
          </div>
        )}
        <p className="text-[11px] text-muted">Plik czyta ten komputer. Do Gemini trafia dopiero po Twojej zgodzie R2. Esc zamyka.</p>
      </div>
    </div>
  );
}
