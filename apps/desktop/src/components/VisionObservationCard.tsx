import { useRef, useState, type ChangeEvent } from "react";
import type { VisionAnalysisResponse, VisionMode } from "../types/system";

interface VisionObservationCardProps {
  result: VisionAnalysisResponse;
  busy: boolean;
  onAnalyze: (options: { mode: VisionMode; image_base64?: string | null }) => void;
  onDismiss: () => void;
}

const VISION_MODES: readonly { id: VisionMode; label: string }[] = [
  { id: "general", label: "Ogólna analiza" },
  { id: "explain_error", label: "Wyjaśnij błąd" },
  { id: "ocr_only", label: "Tylko OCR" },
];

export function VisionObservationCard({
  result,
  busy,
  onAnalyze,
  onDismiss,
}: VisionObservationCardProps) {
  const [showOcr, setShowOcr] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    setUploadError(null);
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const raw = typeof reader.result === "string" ? reader.result : "";
      const base64 = raw.includes(",") ? raw.split(",", 2)[1] ?? "" : raw;
      if (!base64) {
        setUploadError("Nie udało się odczytać wybranego obrazu.");
        return;
      }
      onAnalyze({ mode: result.mode, image_base64: base64 });
    };
    reader.onerror = () => {
      setUploadError("Błąd odczytu pliku obrazu.");
    };
    reader.readAsDataURL(file);
    // Reset input so choosing the same file again still triggers onChange.
    event.target.value = "";
  };

  return (
    <section
      aria-label="Obserwacje Vision — analiza ekranu"
      data-testid="vision-observation-card"
      className="aether-tile-enter aether-card w-full max-w-2xl border border-edge bg-surface p-5 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-edge pb-3">
        <div className="min-w-0 flex-1">
          <p className="text-[11px] font-semibold text-accent-soft">
            Vision · Analiza ekranu
          </p>
          <div
            data-testid="vision-privacy-badges"
            className="mt-1.5 flex flex-wrap items-center gap-1.5"
          >
            <span className="rounded-lg border border-accent/45 bg-accent/15 px-2.5 py-0.5 text-[11px] font-semibold text-accent-text">
              Na żądanie
            </span>
            <span className="rounded-lg border border-edge bg-canvas px-2.5 py-0.5 text-[11px] font-semibold text-fg/80">
              Bez nagrywania w tle
            </span>
            {result.used_cloud ? (
              <span
                data-testid="vision-cloud-badge"
                className="rounded-lg border border-warn/50 bg-warn/15 px-2.5 py-0.5 text-[11px] font-semibold text-warn-text"
              >
                Chmura (za zgodą)
              </span>
            ) : (
              <span
                data-testid="vision-local-badge"
                className="rounded-lg border border-ok/45 bg-ok/15 px-2.5 py-0.5 text-[11px] font-semibold text-ok-text"
              >
                Lokalnie
              </span>
            )}
          </div>
        </div>

        <button
          type="button"
          data-testid="vision-dismiss-btn"
          onClick={onDismiss}
          className="rounded-lg border border-edge bg-canvas px-2.5 py-1.5 text-[11px] font-semibold text-fg/70 transition hover:border-accent-soft/70 hover:text-fg"
        >
          Ukryj
        </button>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {VISION_MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              data-testid={`vision-mode-${m.id}`}
              disabled={busy}
              onClick={() => onAnalyze({ mode: m.id, image_base64: null })}
              className={`rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition disabled:opacity-50 ${
                result.mode === m.id
                  ? "border-accent-soft bg-accent/25 text-fg"
                  : "border-edge bg-canvas text-fg/70 hover:border-accent-soft/60"
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>

        <div>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/png,image/jpeg"
            aria-label="Analizuj obraz PNG/JPG"
            data-testid="vision-file-input"
            onChange={handleFileChange}
            className="hidden"
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => fileInputRef.current?.click()}
            className="rounded-lg border border-edge bg-canvas px-2.5 py-1 text-[11px] font-semibold text-accent-text transition hover:border-accent-soft/70 disabled:opacity-50"
          >
            {busy ? "Analizowanie..." : "Analizuj obraz PNG/JPG"}
          </button>
        </div>
      </div>

      {(result.warning || uploadError) && (
        <p
          data-testid="vision-warning-banner"
          className="mt-3 rounded-lg border border-warn/45 bg-warn/10 px-3 py-2 text-xs text-warn-text"
        >
          {uploadError ?? result.warning}
        </p>
      )}

      {result.summary && (
        <p data-testid="vision-summary" className="mt-3 leading-relaxed text-fg/90">
          {result.summary}
        </p>
      )}

      {result.observations.length > 0 && (
        <div className="mt-3 rounded-lg border border-edge bg-canvas p-3">
          <p className="text-[11px] font-semibold text-muted">
            Obserwacje
          </p>
          <ul
            data-testid="vision-observations-list"
            className="mt-1.5 list-disc space-y-1 pl-4 text-fg/85"
          >
            {result.observations.map((obs, idx) => (
              <li key={idx}>{obs}</li>
            ))}
          </ul>
        </div>
      )}

      {result.detected_errors.length > 0 && (
        <div data-testid="vision-detected-errors" className="mt-3 space-y-2">
          <p className="text-[11px] font-semibold text-danger-text">
            Wykryte błędy i wyjaśnienie ({result.detected_errors.length})
          </p>
          {result.detected_errors.map((err, idx) => (
            <div
              key={idx}
              className="space-y-1.5 rounded-lg border border-danger/40 bg-canvas p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-[11px] font-semibold text-danger-text">
                  {err.kind}
                </span>
              </div>
              <pre className="overflow-x-auto rounded-lg border border-edge bg-surface px-2.5 py-1.5 font-mono text-[11px] text-fg/90">
                {err.excerpt}
              </pre>
              <p className="text-fg/80">
                <strong className="text-fg/95">Możliwa przyczyna:</strong>{" "}
                {err.possible_cause}
              </p>
              {err.suggested_steps.length > 0 && (
                <div>
                  <p className="text-[11px] font-medium text-accent-text">Sugerowane kroki:</p>
                  <ul className="mt-0.5 list-disc pl-4 text-[11px] text-fg/75">
                    {err.suggested_steps.map((step, stepIdx) => (
                      <li key={stepIdx}>{step}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {result.ocr_text.trim().length > 0 && (
        <div className="mt-3 border-t border-edge pt-3">
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              data-testid="vision-ocr-toggle"
              aria-expanded={showOcr}
              onClick={() => setShowOcr((prev) => !prev)}
              className="rounded-lg border border-edge bg-canvas px-3 py-1 text-[11px] font-semibold text-fg/85 transition hover:border-accent-soft/70"
            >
              {showOcr ? "Ukryj tekst OCR" : "Pokaż tekst OCR"}
            </button>
            <span className="text-[11px] tabular-nums text-muted">
              OCR: {result.ocr_engine} · pewność {Math.round(result.ocr_confidence * 100)}%
            </span>
          </div>
          {showOcr && (
            <pre
              data-testid="vision-ocr-preview"
              className="mt-2 max-h-48 overflow-auto rounded-lg border border-edge bg-canvas p-3 font-mono text-[11px] text-fg/85"
            >
              {result.ocr_text}
            </pre>
          )}
        </div>
      )}

      <p
        data-testid="vision-disclaimer"
        className="mt-3 rounded-lg border border-edge bg-canvas px-3 py-2 text-[11px] text-muted"
      >
        {result.disclaimer}
      </p>
    </section>
  );
}
