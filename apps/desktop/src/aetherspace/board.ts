import type { ArSize } from "./registry";

export const INK_COLORS = [
  { value: "#FFFFFF", label: "Biały" },
  { value: "#7B3FE4", label: "Fioletowy" },
  { value: "#7FE3C0", label: "Miętowy" },
] as const;
export type InkColor = (typeof INK_COLORS)[number]["value"];

export const BRUSHES = [
  { width: 2.5, label: "Cienki" },
  { width: 5, label: "Średni" },
  { width: 11, label: "Gruby" },
] as const;

export type BoardTool = "pen" | "eraser" | "laser";
/** Position relative to the canvas (0..1), so a drawing scales with its window. */
export type BoardPoint = [number, number];

export interface Stroke {
  color: InkColor;
  /** Line width in pixels, regardless of the window size. */
  width: number;
  points: BoardPoint[];
}

export const ERASER_RADIUS = 16;
export const LASER_MS = 1500;

export interface LaserPoint {
  at: BoardPoint;
  /** When it was drawn, in milliseconds. */
  t: number;
  /** The first point of a line is not joined to the previous one. */
  start: boolean;
}

/** 1 for a fresh point, 0 once it has faded away. */
export const laserOpacity = (point: LaserPoint, now: number) =>
  Math.min(1, Math.max(0, 1 - (now - point.t) / LASER_MS));

export const liveLaser = (points: LaserPoint[], now: number) =>
  points.filter((point) => laserOpacity(point, now) > 0);

/** Quadratic segments through the midpoints turn sampled points into a smooth line. */
export function strokePath(points: BoardPoint[], size: ArSize = { width: 1000, height: 1000 }): string {
  const at = ([x, y]: BoardPoint) => `${(x * size.width).toFixed(1)} ${(y * size.height).toFixed(1)}`;
  const [first, ...rest] = points;
  if (rest.length === 0) {
    return `M${at(first)}L${at(first)}`;
  }
  const curves = rest
    .slice(0, -1)
    .map((point, i) => `Q${at(point)} ${at([(point[0] + rest[i + 1][0]) / 2, (point[1] + rest[i + 1][1]) / 2])}`);
  return `M${at(first)}${curves.join("")}L${at(rest[rest.length - 1])}`;
}

function distanceToSegment([px, py]: BoardPoint, [ax, ay]: BoardPoint, [bx, by]: BoardPoint): number {
  const [dx, dy] = [bx - ax, by - ay];
  const length = dx * dx + dy * dy;
  const t = length === 0 ? 0 : Math.min(1, Math.max(0, ((px - ax) * dx + (py - ay) * dy) / length));
  return Math.hypot(px - ax - t * dx, py - ay - t * dy);
}

/** Rub out what lies under the eraser, splitting lines. Returns the same array if nothing did. */
export function eraseAt(strokes: Stroke[], at: BoardPoint, size: ArSize): Stroke[] {
  const toPixels = ([x, y]: BoardPoint): BoardPoint => [x * size.width, y * size.height];
  const eraser = toPixels(at);
  let changed = false;
  const next = strokes.flatMap((stroke) => {
    const reach = ERASER_RADIUS + stroke.width / 2;
    const pixels = stroke.points.map(toPixels);
    if (pixels.length === 1) {
      const hit = distanceToSegment(eraser, pixels[0], pixels[0]) < reach;
      changed ||= hit;
      return hit ? [] : [stroke];
    }
    const pieces: BoardPoint[][] = [[stroke.points[0]]];
    for (let i = 1; i < pixels.length; i += 1) {
      if (distanceToSegment(eraser, pixels[i - 1], pixels[i]) < reach) {
        pieces.push([]);
      }
      pieces[pieces.length - 1].push(stroke.points[i]);
    }
    if (pieces.length === 1) {
      return [stroke];
    }
    changed = true;
    return pieces.filter((points) => points.length > 1).map((points) => ({ ...stroke, points }));
  });
  return changed ? next : strokes;
}

/** Render the drawing (never the laser) to a PNG with the dark background it was drawn on. */
export async function strokesToPng(strokes: Stroke[], size: ArSize): Promise<Blob | null> {
  const canvas = document.createElement("canvas");
  const scale = 2;
  canvas.width = Math.max(1, Math.round(size.width * scale));
  canvas.height = Math.max(1, Math.round(size.height * scale));
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    return null;
  }
  ctx.fillStyle = "#0B0C10";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.scale(scale, scale);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const stroke of strokes) {
    ctx.strokeStyle = stroke.color;
    ctx.lineWidth = stroke.width;
    ctx.stroke(new Path2D(strokePath(stroke.points, size)));
  }
  return new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
}
