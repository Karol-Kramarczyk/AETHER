/** Local .stl / .obj parsing with hard limits, so that a huge file cannot freeze the window. */

export const MAX_MODEL_BYTES = 25 * 1024 * 1024;
export const MAX_TRIANGLES = 250_000;

export interface Mesh {
  /** Nine numbers per triangle, centred and scaled to fit a unit sphere, Y pointing up. */
  positions: Float32Array;
  triangles: number;
}

export class ModelError extends Error {}

const tooManyTriangles = () =>
  new ModelError(`Model ma za dużo trójkątów (limit: ${MAX_TRIANGLES.toLocaleString("pl-PL")}).`);

/** STL files are Z-up by convention; the preview is Y-up. */
function zUpToYUp(positions: Float32Array): Float32Array {
  for (let i = 0; i < positions.length; i += 3) {
    const y = positions[i + 1];
    positions[i + 1] = positions[i + 2];
    positions[i + 2] = -y;
  }
  return positions;
}

function parseBinaryStl(view: DataView, triangles: number): Float32Array {
  if (triangles > MAX_TRIANGLES) {
    throw tooManyTriangles();
  }
  const positions = new Float32Array(triangles * 9);
  for (let t = 0; t < triangles; t += 1) {
    const start = 84 + t * 50 + 12; // the stored normal is skipped
    for (let i = 0; i < 9; i += 1) {
      positions[t * 9 + i] = view.getFloat32(start + i * 4, true);
    }
  }
  return positions;
}

function parseAsciiStl(text: string): Float32Array {
  const values: number[] = [];
  const vertex = /vertex\s+(\S+)\s+(\S+)\s+(\S+)/gi;
  for (let match = vertex.exec(text); match; match = vertex.exec(text)) {
    values.push(Number(match[1]), Number(match[2]), Number(match[3]));
    if (values.length > MAX_TRIANGLES * 9) {
      throw tooManyTriangles();
    }
  }
  return new Float32Array(values);
}

function parseObj(text: string): Float32Array {
  const vertices: number[] = [];
  const values: number[] = [];
  const line = /^[ \t]*(v|f)[ \t]+(.+)$/gm;
  for (let match = line.exec(text); match; match = line.exec(text)) {
    const parts = match[2].trim().split(/\s+/);
    if (match[1] === "v") {
      vertices.push(Number(parts[0]), Number(parts[1]), Number(parts[2]));
      continue;
    }
    const count = vertices.length / 3;
    const corners = parts.map((part) => {
      const index = parseInt(part, 10); // "7/1/3" -> 7
      const resolved = index < 0 ? count + index : index - 1;
      if (!(resolved >= 0 && resolved < count)) {
        throw new ModelError("Plik OBJ odwołuje się do nieistniejącego wierzchołka.");
      }
      return resolved * 3;
    });
    for (let i = 1; i + 1 < corners.length; i += 1) {
      for (const at of [corners[0], corners[i], corners[i + 1]]) {
        values.push(vertices[at], vertices[at + 1], vertices[at + 2]);
      }
    }
    if (values.length > MAX_TRIANGLES * 9) {
      throw tooManyTriangles();
    }
  }
  return new Float32Array(values);
}

function normalize(positions: Float32Array): Mesh {
  if (positions.length < 9 || positions.length % 9 !== 0) {
    throw new ModelError("W pliku nie ma poprawnych trójkątów.");
  }
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < positions.length; i += 1) {
    if (!Number.isFinite(positions[i])) {
      throw new ModelError("Plik zawiera nieprawidłowe współrzędne.");
    }
    min[i % 3] = Math.min(min[i % 3], positions[i]);
    max[i % 3] = Math.max(max[i % 3], positions[i]);
  }
  let radius = 0;
  for (let i = 0; i < positions.length; i += 1) {
    positions[i] -= (min[i % 3] + max[i % 3]) / 2;
    if (i % 3 === 2) {
      radius = Math.max(radius, Math.hypot(positions[i - 2], positions[i - 1], positions[i]));
    }
  }
  for (let i = 0; i < positions.length; i += 1) {
    positions[i] /= radius || 1;
  }
  return { positions, triangles: positions.length / 9 };
}

/** Throws a `ModelError` with a message for the user when the file cannot be shown. */
export function checkModelFile(name: string, size: number): void {
  if (!/\.(stl|obj)$/i.test(name)) {
    throw new ModelError("Obsługiwane są tylko pliki .stl i .obj.");
  }
  if (size > MAX_MODEL_BYTES) {
    throw new ModelError(`Plik jest za duży (limit: ${MAX_MODEL_BYTES / 1024 / 1024} MB).`);
  }
}

export function parseModel(name: string, buffer: ArrayBuffer): Mesh {
  checkModelFile(name, buffer.byteLength);
  if (/\.obj$/i.test(name)) {
    return normalize(parseObj(new TextDecoder().decode(buffer)));
  }
  // Some binary files also begin with "solid", so the declared size decides.
  const view = new DataView(buffer);
  const declared = buffer.byteLength >= 84 ? view.getUint32(80, true) : -1;
  if (declared > 0 && buffer.byteLength >= 84 + declared * 50) {
    return normalize(zUpToYUp(parseBinaryStl(view, declared)));
  }
  return normalize(zUpToYUp(parseAsciiStl(new TextDecoder().decode(buffer))));
}
