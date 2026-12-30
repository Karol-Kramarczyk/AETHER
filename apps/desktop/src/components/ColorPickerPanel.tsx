import { useCallback, useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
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

function rgbToHex(r: number, g: number, b: number): string {
  return `#${[r, g, b].map((v) => v.toString(16).padStart(2, "0")).join("").toUpperCase()}`;
}

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace("#", "");
  return [
    parseInt(clean.slice(0, 2), 16) || 0,
    parseInt(clean.slice(2, 4), 16) || 0,
    parseInt(clean.slice(4, 6), 16) || 0,
  ];
}

function rgbToHsl(r: number, g: number, b: number): string {
  const rn = r / 255;
  const gn = g / 255;
  const bn = b / 255;
  const max = Math.max(rn, gn, bn);
  const min = Math.min(rn, gn, bn);
  const l = (max + min) / 2;
  let h = 0;
  let s = 0;
  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    if (max === rn) h = (gn - bn) / d + (gn < bn ? 6 : 0);
    else if (max === gn) h = (bn - rn) / d + 2;
    else h = (rn - gn) / d + 4;
    h /= 6;
  }
  return `hsl(${Math.round(h * 360)}, ${Math.round(s * 100)}%, ${Math.round(l * 100)}%)`;
}

export interface ColorPickerPanelProps {
  transport?: AetherTransport;
  onClose: () => void;
}

/** Smoked Optical Glass Color Picker & Pixel Ruler (/pick). Zero disk writes, R4-safe backend capture + Web fallback. */
export function ColorPickerPanel({ transport, onClose }: ColorPickerPanelProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [capturing, setCapturing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [sourceLabel, setSourceLabel] = useState<string>("Plansza podglądu (kliknij punkt A i B)");
  const [sample, setSample] = useState<ColorSample>({
    hex: "#38BDF8",
    rgb: "rgb(56, 189, 248)",
    hsl: "hsl(199, 93%, 60%)",
    x: 0,
    y: 0,
  });
  const [pointA, setPointA] = useState<RulerPoint | null>(null);
  const [pointB, setPointB] = useState<RulerPoint | null>(null);
  const [capturedImg, setCapturedImg] = useState<HTMLImageElement | null>(null);

  useEscapeLayer(true, ESC.menu, onClose);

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
        const grad = ctx.createLinearGradient(0, 0, 420, 170);
        grad.addColorStop(0, "#04070D");
        grad.addColorStop(0.35, "#1E3A5F");
        grad.addColorStop(0.68, "#38BDF8");
        grad.addColorStop(1, "#7B3FE4");
        ctx.fillStyle = grad;
        ctx.fillRect(0, 0, 420, 170);
        // Calibration swatches for quick testing in headless/web mode
        const swatches = ["#04070D", "#38BDF8", "#7B3FE4", "#10B981", "#F59E0B", "#EF4444"];
        swatches.forEach((col, i) => {
          ctx.fillStyle = col;
          ctx.fillRect(16 + i * 64, 118, 52, 34);
        });
      }

      if (a) {
        ctx.strokeStyle = "#F0F6FC";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(a.x, a.y, 4, 0, Math.PI * 2);
        ctx.stroke();
      }
      if (a && b) {
        ctx.strokeStyle = "#38BDF8";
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
      const r = px[0] ?? 56;
      const g = px[1] ?? 189;
      const b = px[2] ?? 248;
      setSample({
        hex: rgbToHex(r, g, b),
        rgb: `rgb(${r}, ${g}, ${b})`,
        hsl: rgbToHsl(r, g, b),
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

  const handleCaptureScreen = async () => {
    if (!transport?.pickScreenImage) {
      setError("Przechwytywanie ekranu jest niedostępne w tym trybie — użyj planszy lub EyeDropper.");
      return;
    }
    setCapturing(true);
    setError(null);
    try {
      const res = await transport.pickScreenImage();
      if (res.cancelled || !res.image_base64) {
        return;
      }
      const img = new Image();
      img.onload = () => {
        setCapturedImg(img);
        setPointA(null);
        setPointB(null);
        setSourceLabel(`Zrzut z RAM (${res.width} × ${res.height} px, bez zapisu na dysk)`);
      };
      img.src = `data:image/png;base64,${res.image_base64}`;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Nie udało się przechwycić obszaru ekranu.");
    } finally {
      setCapturing(false);
    }
  };

  const hasEyeDropper = typeof window !== "undefined" && "EyeDropper" in window;
  const handleEyeDropper = async () => {
    const Ctor = (window as unknown as { EyeDropper?: new () => EyeDropperLike }).EyeDropper;
    if (!Ctor) return;
    try {
      const res = await new Ctor().open();
      const [r, g, b] = hexToRgb(res.sRGBHex);
      setSample({
        hex: res.sRGBHex.toUpperCase(),
        rgb: `rgb(${r}, ${g}, ${b})`,
        hsl: rgbToHsl(r, g, b),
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
      className="aether-float aether-tile-enter w-full space-y-3 rounded-2xl p-4 text-xs text-fg"
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">Color Picker & Linijka (/pick)</h3>
          <p className="text-[11px] text-muted">{sourceLabel}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            data-testid="pick-capture-btn"
            disabled={capturing}
            onClick={() => void handleCaptureScreen()}
            className={PRIMARY_BUTTON}
          >
            {capturing ? "Zaznacz obszar…" : "Zrzut ekranu (RAM)"}
          </button>
          {hasEyeDropper && (
            <button type="button" onClick={() => void handleEyeDropper()} className={SECONDARY_BUTTON}>
              EyeDropper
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
        className="max-h-56 w-full cursor-crosshair rounded-xl border border-edge bg-canvas object-contain"
      />

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-edge bg-surface p-3">
        <div className="flex items-center gap-3">
          <span
            data-testid="pick-color-swatch"
            className="h-9 w-9 shrink-0 rounded-lg border border-edge-strong"
            style={{ backgroundColor: sample.hex }}
          />
          <div className="flex flex-wrap gap-1.5">
            {[sample.hex, sample.rgb, sample.hsl].map((val) => (
              <button
                key={val}
                type="button"
                data-testid={val.startsWith("#") ? "pick-copy-hex" : undefined}
                onClick={() => void copyValue(val)}
                className="rounded-lg border border-edge bg-elevated px-2.5 py-1 font-mono text-[11px] hover:border-accent/60"
              >
                {copied === val ? "Skopiowano!" : val}
              </button>
            ))}
          </div>
        </div>

        <div data-testid="pick-ruler-readout" className="font-mono text-[11px] text-muted tabular-nums">
          {pointA && pointB ? (
            <span className="text-accent-text">
              Odległość: <strong>{dist.toFixed(1)} px</strong> (ΔX: {dx} px, ΔY: {dy} px)
            </span>
          ) : pointA ? (
            <span>Punkt A ({pointA.x}, {pointA.y}) — kliknij punkt B, aby zmierzyć</span>
          ) : (
            <span>Kliknij dwa punkty na podglądzie, aby zmierzyć odległość</span>
          )}
        </div>
      </div>
    </section>
  );
}
