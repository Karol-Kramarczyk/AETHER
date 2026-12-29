import { describe, expect, it } from "vitest";
import { MAX_MODEL_BYTES, MAX_TRIANGLES, checkModelFile, parseModel } from "./mesh";
import { createModelRenderer } from "./modelRenderer";

const bytes = (text: string) => new TextEncoder().encode(text).buffer as ArrayBuffer;

const ASCII = `solid test
facet normal 0 0 1
 outer loop
  vertex 0 0 0
  vertex 2 0 0
  vertex 0 0 2e0
 endloop
endfacet
endsolid`;

function binaryStl(triangles: number, declared = triangles, header = "solid lie"): ArrayBuffer {
  const buffer = new ArrayBuffer(84 + triangles * 50);
  new Uint8Array(buffer).set(new TextEncoder().encode(header));
  const view = new DataView(buffer);
  view.setUint32(80, declared, true);
  for (let t = 0; t < triangles; t += 1) {
    [0, 0, 0, 4, 0, 0, 0, 4, t].forEach((value, i) => view.setFloat32(84 + t * 50 + 12 + i * 4, value, true));
  }
  return buffer;
}

describe("model parser", () => {
  it("reads ASCII STL, centred, scaled and with Z up", () => {
    const mesh = parseModel("a.STL", bytes(ASCII));
    expect(mesh.triangles).toBe(1);
    const radius = Math.hypot(...mesh.positions.slice(0, 3));
    expect(radius).toBeCloseTo(1);
    expect(mesh.positions[7]).toBeGreaterThan(mesh.positions[1]); // the point with the highest Z
  });

  it("reads binary STL even when it starts with the word solid", () => {
    expect(parseModel("b.stl", binaryStl(3)).triangles).toBe(3);
  });

  it("reads OBJ with polygons, slashes and negative indices", () => {
    const obj = "# c\nv 0 0 0\nv 1 0 0\r\nv 1 1 0\nv 0 1 0\nvn 0 0 1\nf 1/1/1 2//1 3 4\nf -4 -3 -2\n";
    expect(parseModel("c.obj", bytes(obj)).triangles).toBe(3);
  });

  it.each([
    ["d.obj", bytes("v 0 0 0\nf 1 2 3"), /nieistniejącego/],
    ["e.stl", bytes("to nie jest model"), /trójkątów/],
    ["f.stl", bytes(ASCII.replace("2e0", "abc")), /współrzędne/],
    ["g.exe", bytes(ASCII), /tylko pliki/],
    ["h.stl", binaryStl(MAX_TRIANGLES + 1), /za dużo trójkątów/],
  ])("rejects %s", (name, buffer, message) => {
    expect(() => parseModel(name, buffer)).toThrow(message);
  });

  it("checks the size before the file is read", () => {
    expect(() => checkModelFile("a.stl", MAX_MODEL_BYTES)).not.toThrow();
    expect(() => checkModelFile("a.stl", MAX_MODEL_BYTES + 1)).toThrow(/za duży/);
  });

  it("falls back to a 2D wireframe without WebGL, and to nothing without any canvas", () => {
    const mesh = parseModel("a.stl", bytes(ASCII));
    const canvas = document.createElement("canvas");
    let lines = 0;
    const flat = {
      clearRect() {}, beginPath() {}, moveTo() {}, closePath() {}, stroke() {},
      lineTo: (x: number, y: number) => {
        expect(Number.isFinite(x + y)).toBe(true);
        lines += 1;
      },
    };
    canvas.getContext = ((kind: string) => (kind === "2d" ? flat : null)) as never;
    createModelRenderer(canvas, mesh)!.draw({ yaw: 1, pitch: 0.5, zoom: 1 });
    expect(lines).toBe(2);
    canvas.getContext = () => null;
    expect(createModelRenderer(canvas, mesh)).toBeNull();
  });
});
