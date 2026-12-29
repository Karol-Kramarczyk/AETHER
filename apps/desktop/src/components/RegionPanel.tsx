import { useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import type { ScreenRegion, TaskRecord, VisionMode } from "../types/system";
import { CopyButton } from "./plugins/ResultView";
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from "./settings/ui";

/** What to do with the marked area. The picture stays in backend memory; only R2 consent sends it out. */
export function RegionPanel({
  region,
  transport,
  onTask,
  onAgain,
  onDismiss,
}: {
  region: ScreenRegion;
  transport: AetherTransport;
  onTask: (task: TaskRecord) => void;
  onAgain: () => void;
  onDismiss: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const analyze = async (mode: VisionMode) => {
    setBusy(true);
    setError(null);
    try {
      const response = await transport.analyzeScreenRegion!(region.ref, mode);
      if ("task" in response) {
        onTask(response.task);
      } else {
        setText(response.result.ocr_text);
        setError(response.result.ocr_text ? null : (response.result.warning ?? "Nie znaleziono tekstu."));
      }
    } catch (err) {
      setError(errorText(err, "Nie udało się odczytać zaznaczonego obszaru."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      aria-label="Zaznaczony obszar"
      data-testid="region-panel"
      className="w-full space-y-2.5 rounded-xl border border-white/10 bg-[#111217] p-3 text-xs text-[#F2F2F5]"
    >
      <p className="font-medium">
        Zaznaczony obszar{" "}
        <span className="font-normal text-[#F2F2F5]/55 tabular-nums">
          {region.width} × {region.height} px
        </span>
      </p>
      <div className="flex flex-wrap gap-1.5">
        <button type="button" disabled={busy} onClick={() => void analyze("ocr_only")} className={PRIMARY_BUTTON}>
          {busy ? "Czytam…" : "Odczytaj tekst lokalnie"}
        </button>
        <button type="button" disabled={busy} onClick={() => void analyze("general")} className={SECONDARY_BUTTON}>
          Opisz w Gemini (R2)
        </button>
        <button type="button" disabled={busy} onClick={() => void analyze("explain_error")} className={SECONDARY_BUTTON}>
          Wyjaśnij błąd (R2)
        </button>
      </div>
      {text && (
        <>
          <pre
            data-testid="region-text"
            className="max-h-48 overflow-auto rounded-lg bg-[#0B0C10] p-2.5 font-mono text-[11px] whitespace-pre-wrap select-text"
          >
            {text}
          </pre>
          <CopyButton key={text} text={text} />
        </>
      )}
      {error && (
        <p role="alert" className="text-[#F2C97D]">
          {error}
        </p>
      )}
      <div className="flex gap-3 text-[#F2F2F5]/55">
        <button type="button" onClick={onAgain} className="hover:text-white">
          Zaznacz ponownie
        </button>
        <button type="button" onClick={onDismiss} className="hover:text-white">
          Zamknij
        </button>
      </div>
    </section>
  );
}
