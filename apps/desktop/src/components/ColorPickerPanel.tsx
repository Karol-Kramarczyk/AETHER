import { useCallback, useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { hexToRgb, hslText, rgbText, rgbToHex, type Rgb } from "../services/color";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
import type { ScreenPickImage } from "../types/system";
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from "./settings/ui";

interface ColorSample {
  hex: string;
  rgb: string;
  hsl: string;
  x: number;
  y: number;
}

interface RulerPoint {
  x: number;
  y: number;
}

interface EyeDropperResult {
  sRGBHex: string;
}

interface EyeDropperLike {
  open(): Promise<EyeDropperResult>;
}

export interface ColorPickerPanelProps {
  transport?: AetherTransport;
  initialImage?: ScreenPickImage | null;
  compact?: boolean;
  onExpandFull?: () => void;
  onClose: () => void;
}

/** Smoked Optical Glass Color Picker & Pixel Ruler (/pick). Zero disk writes, R4-safe live desktop capture. */
export function ColorPickerPanel({
  transport,
  initialImage = null,
  compact = false,
  onExpandFull,
  onClose,
}: ColorPickerPanelProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const autoStartedRef = useRef(false);
  const [capturing, setCapturing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [sourceLabel, setSourceLabel] = useState<string>(
    initialImage?.image_base64
      ? `Zrzut pulpitu w RAM (${initialImage.width} × ${initialImage.height} px, bez zapisu na dysk)`
      : "Wybierz wycinek pulpitu lub zrzut całego ekranu (tylko w RAM)"
  );
  const [sample, setSample] = useState<ColorSample | null>(null);
  const [pointA, setPointA] = useState<RulerPoint | null>(null);
  const [pointB, setPointB] = useState<RulerPoint | null>(null);
  const [capturedImg, setCapturedImg] = useState<HTMLImageElement | null>(null);

  useEscapeLayer(true, ESC.menu, onClose);

  const loadImageResult = useCallback((res: ScreenPickImage) => {
    if (res.cancelled || !res.image_base64) {
      return;
    }
    const img = new Image();
    img.onload = () => {
      setCapturedImg(img);
      setPointA(null);
      setPointB(null);
      setSourceLabel(`Zrzut pulpitu w RAM (${res.width} × ${res.height} px, bez zapisu na dysk)`);
    };
    img.src = `data:image/png;base64,${res.image_base64}`;
  }, []);

  useEffect(() => {
    if (initialImage?.image_base64) {
      loadImageResult(initialImage);
    }
  }, [initialImage, loadImageResult]);

  const drawCanvas = useCallback(
    (img: HTMLImageElement | null, a: RulerPoint | null, b: RulerPoint | null) => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      if (!ctx) return;

      if (img) {
        canvas.width = img.naturalWidth || 420;
        canvas.height = img.naturalHeight || 200;
        ctx.drawImage(img, 0, 0);
      } else {
        canvas.width = 420;
        canvas.height = 170;
        ctx.fillStyle = "#080B12";
        ctx.fillRect(0, 0, 420, 170);
      }

      if (a) {
        ctx.strokeStyle = "#F0F6FC";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(a.x, a.y, 4, 0, Math.PI * 2);
        ctx.stroke();
      }
      if (a && b) {
        ctx.strokeStyle = "#E0D7FD";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(b.x, b.y, 4, 0, Math.PI * 2);
        ctx.stroke();
      }
    },
    []
  );

  useEffect(() => {
    drawCanvas(capturedImg, pointA, pointB);
  }, [capturedImg, drawCanvas, pointA, pointB]);

  const handleCaptureScreen = useCallback(
    async (mode: "region" | "desktop" = "region") => {
      const fn = mode === "desktop" ? transport?.captureDesktopImage : transport?.pickScreenImage;
      if (!fn) {
        setError("Przechwytywanie ekranu jest niedostępne w tym trybie — użyj kroplomierza EyeDropper.");
        return;
      }
      setCapturing(true);
      setError(null);
      try {
        const res = await fn();
        if (res.cancelled || !res.image_base64) {
          return;
        }
        loadImageResult(res);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Nie udało się przechwycić obszaru ekranu.");
      } finally {
        setCapturing(false);
      }
    },
    [loadImageResult, transport]
  );

  useEffect(() => {
    if (autoStartedRef.current || initialImage?.image_base64 || !transport?.pickScreenImage) {
      return;
    }
    autoStartedRef.current = true;
    void handleCaptureScreen("region");
  }, [handleCaptureScreen, initialImage, transport]);

  const handleCanvasClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    // `object-contain` centres the picture, so there may be empty bands around it.
    const scale = Math.min(rect.width / canvas.width, rect.height / canvas.height) || 1;
    const x = Math.floor((e.clientX - rect.left - (rect.width - canvas.width * scale) / 2) / scale);
    const y = Math.floor((e.clientY - rect.top - (rect.height - canvas.height * scale) / 2) / scale);
    if (x < 0 || y < 0 || x >= canvas.width || y >= canvas.height) return;

    // Read pixel before drawing overlay dots
    drawCanvas(capturedImg, null, null);
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (ctx) {
      const px = ctx.getImageData(x, y, 1, 1).data;
      const rgb: Rgb = [px[0] ?? 0, px[1] ?? 0, px[2] ?? 0];
      setSample({
        hex: rgbToHex(rgb),
        rgb: rgbText(rgb),
        hsl: hslText(rgb),
        x,
        y,
      });
    }

    if (!pointA || pointB) {
      setPointA({ x, y });
      setPointB(null);
    } else {
      setPointB({ x, y });
    }
  };

  const hasEyeDropper = typeof window !== "undefined" && "EyeDropper" in window;
  const handleEyeDropper = async () => {
    const Ctor = (window as unknown as { EyeDropper?: new () => EyeDropperLike }).EyeDropper;
    if (!Ctor) return;
    try {
      const res = await new Ctor().open();
      const rgb = hexToRgb(res.sRGBHex) ?? [0, 0, 0];
      setSample({
        hex: res.sRGBHex.toUpperCase(),
        rgb: rgbText(rgb),
        hsl: hslText(rgb),
        x: 0,
        y: 0,
      });
    } catch {
      // User cancelled EyeDropper
    }
  };

  const copyValue = async (val: string) => {
    try {
      await navigator.clipboard?.writeText(val);
    } catch {
      // Ignore headless clipboard restrictions
    }
    setCopied(val);
    window.setTimeout(() => setCopied((prev) => (prev === val ? null : prev)), 1400);
  };

  const dx = pointA && pointB ? Math.abs(pointB.x - pointA.x) : 0;
  const dy = pointA && pointB ? Math.abs(pointB.y - pointA.y) : 0;
  const dist = pointA && pointB ? Math.hypot(dx, dy) : 0;

  return (
    <section
      aria-label="Color Picker i Linijka"
      data-testid="color-picker-panel"
      className={`w-full space-y-2.5 text-xs text-fg ${compact ? "" : "aether-float aether-tile-enter rounded-2xl p-4"}`}
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-semibold">Color Picker i Linijka (/pick)</h3>
          <p className="truncate text-[11px] text-muted">{sourceLabel}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            data-testid="pick-capture-btn"
            disabled={capturing}
            onClick={() => void handleCaptureScreen("region")}
            className={PRIMARY_BUTTON}
          >
            {capturing ? "Zaznacz obszar…" : "Zaznacz wycinek"}
          </button>
          {transport?.captureDesktopImage && (
            <button
              type="button"
              data-testid="pick-desktop-btn"
              disabled={capturing}
              onClick={() => void handleCaptureScreen("desktop")}
              className={SECONDARY_BUTTON}
            >
              Cały ekran
            </button>
          )}
          {hasEyeDropper && (
            <button type="button" onClick={() => void handleEyeDropper()} className={SECONDARY_BUTTON}>
              EyeDropper
            </button>
          )}
          {onExpandFull && (
            <button type="button" onClick={onExpandFull} className={SECONDARY_BUTTON}>
              Otwórz
            </button>
          )}
          <button type="button" onClick={onClose} className={SECONDARY_BUTTON}>
            Zamknij
          </button>
        </div>
      </header>

      {error && (
        <p role="alert" className="rounded-lg bg-danger/10 px-3 py-1.5 text-danger-text">
          {error}
        </p>
      )}

      <canvas
        ref={canvasRef}
        width={420}
        height={170}
        data-testid="pick-canvas"
        onClick={handleCanvasClick}
        className={`${compact ? "max-h-40" : "max-h-60"} w-full cursor-crosshair rounded-xl border border-edge bg-canvas object-contain`}
      />

      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-edge bg-surface p-2.5">
        {sample ? (
          <div className="flex items-center gap-2.5">
            <span
              data-testid="pick-color-swatch"
              className="h-8 w-8 shrink-0 rounded-lg border border-edge-strong"
              style={{ backgroundColor: sample.hex }}
            />
            <div className="flex flex-wrap gap-1.5">
              {[sample.hex, sample.rgb, sample.hsl].map((val) => (
                <button
                  key={val}
                  type="button"
                  data-testid={val.startsWith("#") ? "pick-copy-hex" : undefined}
                  onClick={() => void copyValue(val)}
                  className="rounded-lg border border-edge bg-elevated px-2 py-1 font-mono text-[11px] lit-ring-accent/60"
                >
                  {copied === val ? "Skopiowano!" : val}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <span className="text-[11px] text-muted">
            {capturing ? "Wybierz obszar na pulpicie…" : "Kliknij piksel na zrzucie, aby pobrać kolor"}
          </span>
        )}

        <div data-testid="pick-ruler-readout" className="font-mono text-[11px] text-muted tabular-nums">
          {pointA && pointB ? (
            <span className="text-accent-text">
              Odległość: <strong>{dist.toFixed(1)} px</strong> (ΔX: {dx} px, ΔY: {dy} px)
            </span>
          ) : pointA ? (
            <span>Punkt A ({pointA.x}, {pointA.y}) — kliknij punkt B, aby zmierzyć</span>
          ) : (
            <span>Kliknij dwa punkty na zrzucie, aby zmierzyć odległość</span>
          )}
        </div>
      </div>
    </section>
  );
}
