import type { Mesh } from "./mesh";

export interface ModelPose {
  yaw: number;
  pitch: number;
  zoom: number;
}

export interface ModelRenderer {
  draw(pose: ModelPose): void;
  dispose(): void;
}

/** Without WebGL only a sample of a dense model is drawn, to stay responsive. */
const FALLBACK_TRIANGLES = 4000;
const CAMERA_DISTANCE = 3.2;

const VERTEX = `#version 300 es
in vec3 position;
uniform mat3 rotation;
uniform vec2 scale;
out vec3 corner;
out vec3 point;
void main() {
  point = rotation * position;
  int i = gl_VertexID % 3;
  corner = vec3(i == 0, i == 1, i == 2);
  float w = ${CAMERA_DISTANCE} - point.z;
  gl_Position = vec4(point.xy * scale, ((w - 2.0) / 1.2 - 1.0) * w, w);
}`;

// Smoked violet glass, denser towards the silhouette, with thin white edges. Edges fade out where
// triangles get as small as pixels, otherwise a dense model would turn solid white.
const FRAGMENT = `#version 300 es
precision highp float;
in vec3 corner;
in vec3 point;
out vec4 color;
void main() {
  float facing = abs(normalize(cross(dFdx(point), dFdy(point))).z);
  vec3 width = fwidth(corner);
  vec3 near = smoothstep(vec3(0.0), width * 1.3, corner);
  float edge = 1.0 - min(near.x, min(near.y, near.z));
  edge *= clamp(1.3 - 3.0 * max(width.x, max(width.y, width.z)), 0.0, 1.0);
  vec3 glass = vec3(0.482, 0.247, 0.894) * (0.55 + 0.45 * facing);
  float alpha = mix(0.75 - 0.4 * facing, 0.9, edge);
  color = vec4(mix(glass, vec3(1.0), edge * 0.8) * alpha, alpha);
}`;

/** Row-major rotation: yaw around the vertical axis, then pitch around the horizontal one. */
export function rotationMatrix({ yaw, pitch }: ModelPose): number[] {
  const [sy, cy, sp, cp] = [Math.sin(yaw), Math.cos(yaw), Math.sin(pitch), Math.cos(pitch)];
  return [cy, 0, sy, sp * sy, cp, -sp * cy, -cp * sy, sp, cp * cy];
}

/** Match the drawing buffer to the element; returns the scale keeping proportions. */
function fitCanvas(canvas: HTMLCanvasElement, zoom: number): [number, number] {
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  const width = Math.max(1, Math.round(canvas.clientWidth * ratio));
  const height = Math.max(1, Math.round(canvas.clientHeight * ratio));
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const size = 2.8 * zoom * Math.min(width, height);
  return [size / width, size / height];
}

function createWebGl(canvas: HTMLCanvasElement, mesh: Mesh): ModelRenderer | null {
  const gl = canvas.getContext("webgl2", { alpha: true, antialias: true });
  if (!gl) {
    return null;
  }
  const program = gl.createProgram();
  for (const [type, source] of [
    [gl.VERTEX_SHADER, VERTEX],
    [gl.FRAGMENT_SHADER, FRAGMENT],
  ] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return null;
  }
  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, mesh.positions, gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, "position");
  const rotation = gl.getUniformLocation(program, "rotation");
  const scale = gl.getUniformLocation(program, "scale");
  const count = mesh.triangles * 3;

  return {
    draw(pose) {
      const [sx, sy] = fitCanvas(canvas, pose.zoom);
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.useProgram(program);
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.enableVertexAttribArray(position);
      gl.vertexAttribPointer(position, 3, gl.FLOAT, false, 0, 0);
      gl.uniformMatrix3fv(rotation, true, rotationMatrix(pose));
      gl.uniform2f(scale, sx, sy);
      gl.enable(gl.DEPTH_TEST);
      gl.depthFunc(gl.LEQUAL);
      // Depth first: only the nearest surface is tinted, so the camera stays visible behind it.
      gl.disable(gl.BLEND);
      gl.colorMask(false, false, false, false);
      gl.drawArrays(gl.TRIANGLES, 0, count);
      gl.colorMask(true, true, true, true);
      gl.drawArrays(gl.TRIANGLES, 0, count);
    },
    dispose() {
      gl.deleteBuffer(buffer);
      gl.deleteProgram(program);
    },
  };
}

function createWireframe(canvas: HTMLCanvasElement, mesh: Mesh): ModelRenderer | null {
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    return null;
  }
  const step = Math.max(1, Math.ceil(mesh.triangles / FALLBACK_TRIANGLES));
  return {
    draw(pose) {
      const [sx, sy] = fitCanvas(canvas, pose.zoom);
      const m = rotationMatrix(pose);
      const p = mesh.positions;
      const project = (i: number): [number, number] => {
        const w = CAMERA_DISTANCE - (m[6] * p[i] + m[7] * p[i + 1] + m[8] * p[i + 2]);
        const x = ((m[0] * p[i] + m[1] * p[i + 1] + m[2] * p[i + 2]) * sx) / w;
        const y = ((m[3] * p[i] + m[4] * p[i + 1] + m[5] * p[i + 2]) * sy) / w;
        return [((x + 1) / 2) * canvas.width, ((1 - y) / 2) * canvas.height];
      };
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue("--accent-soft").trim();
      ctx.beginPath();
      for (let t = 0; t < mesh.triangles; t += step) {
        ctx.moveTo(...project(t * 9));
        ctx.lineTo(...project(t * 9 + 3));
        ctx.lineTo(...project(t * 9 + 6));
        ctx.closePath();
      }
      ctx.stroke();
    },
    dispose() {},
  };
}

/** WebGL if possible, a plain wireframe otherwise, null when the browser cannot draw at all. */
export function createModelRenderer(canvas: HTMLCanvasElement, mesh: Mesh): ModelRenderer | null {
  return createWebGl(canvas, mesh) ?? createWireframe(canvas, mesh);
}
