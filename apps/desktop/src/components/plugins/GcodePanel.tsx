import { useCallback, useEffect, useRef, useState } from "react";
import { DataList, FIELD } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface Files {
  files: Array<{ name: string; size: number; modified: number }>;
  summary: string;
}

type Range = [number, number];

interface Inspection {
  name: string;
  box: { x: Range; y: Range; z: Range } | null;
  seconds: number;
  time_source: string;
  filament_mm: number;
  nozzle: number[];
  bed: number[];
  layer_count: number;
  warnings: string[];
  area: { x: number; y: number; z: number; clip_margin: number };
}

interface Layer {
  number: number;
  z: number;
  segments: Array<[number, number, number, number]>;
  total: number;
}

const LAYER_DELAY_MS = 120;
const decimal = (value: number, digits = 1) => value.toFixed(digits).replace(".", ",");

function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} godz ${minutes % 60} min`;
}

function LayerView({ layer, area }: { layer: Layer | null; area: Inspection["area"] }) {
  const ref = useRef<HTMLCanvasElement | null>(null);
  useEffect(() => {
    const canvas = ref.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) {
      return;
    }
    const scale = canvas.width / area.x;
    const colors = getComputedStyle(document.documentElement);
    const accent = colors.getPropertyValue("--accent-soft").trim();
    context.fillStyle = colors.getPropertyValue("--bg").trim();
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.strokeStyle = colors.getPropertyValue("--border-strong").trim();
    context.setLineDash([4, 4]);
    const margin = area.clip_margin * scale;
    context.strokeRect(margin, margin, canvas.width - 2 * margin, canvas.height - 2 * margin);
    context.setLineDash([]);
    context.strokeStyle = accent;
    context.lineWidth = 1.2;
    context.beginPath();
    for (const [x1, y1, x2, y2] of layer?.segments ?? []) {
      context.moveTo(x1 * scale, canvas.height - y1 * scale);
      context.lineTo(x2 * scale, canvas.height - y2 * scale);
    }
    context.stroke();
  }, [area, layer]);
  return (
    <canvas
      ref={ref}
      data-testid="gcode-layer"
      role="img"
      aria-label={layer ? `Warstwa ${layer.number}, Z ${layer.z} mm, odcinków ${layer.total}` : "Podgląd warstwy"}
      width={640}
      height={Math.max(1, Math.round((640 * area.y) / area.x))}
      className="w-full max-w-md rounded-lg border border-edge"
    />
  );
}

export function GcodePanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [list, setList] = useState<Files | null>(null);
  const [name, setName] = useState("");
  const [details, setDetails] = useState<Inspection | null>(null);
  const [number, setNumber] = useState(1);
  const [layer, setLayer] = useState<Layer | null>(null);

  useEffect(() => void run<Files>("files").then((found) => found && setList(found)), [run]);

  const inspect = useCallback(
    async (file: string) => {
      setName(file);
      setDetails(null);
      setLayer(null);
      const found = file ? await run<Inspection>("inspect", { name: file }) : null;
      if (found) {
        setDetails(found);
        setNumber(1);
      }
    },
    [run]
  );

  const inspected = details?.layer_count ? details.name : null;
  useEffect(() => {
    if (!inspected) {
      return;
    }
    let stale = false;
    const timer = window.setTimeout(
      () => void run<Layer>("layer", { name: inspected, number }).then((found) => !stale && found && setLayer(found)),
      LAYER_DELAY_MS
    );
    return () => {
      stale = true;
      window.clearTimeout(timer);
    };
  }, [inspected, number, run]);

  return (
    <div data-testid="gcode-panel" className="space-y-4">
      {list?.files.length === 0 && <Notice tone="info">{list.summary}</Notice>}
      {list && list.files.length > 0 && (
        <select aria-label="Plik G-code" value={name} onChange={(e) => void inspect(e.target.value)} className={`${FIELD} w-full`}>
          <option value="">Wybierz plik…</option>
          {list.files.map((file) => (
            <option key={file.name} value={file.name}>
              {file.name} ({decimal(file.size / 1024 / 1024)} MB)
            </option>
          ))}
        </select>
      )}
      {error && <Notice>{error}</Notice>}
      {name && !details && busy && <p role="status">Czytam plik…</p>}
      {details && (
        <>
          {details.warnings.length > 0 ? (
            <ul role="alert" className="space-y-1 rounded-lg bg-warn/12 px-3 py-2 text-warn-text">
              {details.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          ) : (
            <p className="text-ok-text">Mieści się w obszarze roboczym, z marginesem na klipsy.</p>
          )}
          <DataList
            items={[
              ["Czas", `${duration(details.seconds)} (${details.time_source === "slicer" ? "ze slicera" : "szacunek"})`],
              ["Filament", `${decimal(details.filament_mm / 1000, 2)} m`],
              ["Warstwy", details.layer_count],
              ["Dysza", details.nozzle.map((value) => `${value} °C`).join(", ") || "–"],
              ["Stół", details.bed.map((value) => `${value} °C`).join(", ") || "–"],
              ...(details.box
                ? [
                    [
                      "Wymiary X × Y × Z",
                      `${(["x", "y", "z"] as const)
                        .map((axis) => decimal(details.box![axis][1] - (axis === "z" ? 0 : details.box![axis][0])))
                        .join(" × ")} mm`,
                    ] as [string, string],
                  ]
                : []),
            ]}
          />
          {details.layer_count > 0 && (
            <>
              <LayerView layer={layer} area={details.area} />
              <label className="flex max-w-md items-center gap-3">
                <span className="shrink-0 tabular-nums">
                  {`Warstwa ${number} z ${details.layer_count}`}
                </span>
                <input
                  type="range"
                  aria-label="Numer warstwy"
                  min={1}
                  max={details.layer_count}
                  value={number}
                  onChange={(e) => setNumber(Number(e.target.value))}
                  className="min-w-0 flex-1 accent-accent"
                />
                <span className="w-20 shrink-0 text-right text-muted tabular-nums">{layer ? `Z ${layer.z} mm` : ""}</span>
              </label>
            </>
          )}
        </>
      )}
    </div>
  );
}
