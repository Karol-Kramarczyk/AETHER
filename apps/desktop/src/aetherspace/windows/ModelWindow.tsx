import { useEffect, useRef, useState, type DragEvent, type MouseEvent } from "react";
import { HAND_CLICK_DETAIL } from "../handPointer";
import { checkModelFile, ModelError, parseModel } from "../mesh";
import { createModelRenderer, type ModelRenderer } from "../modelRenderer";
import { usePointerDrag } from "../pointerDrag";
import type { ArWindowProps } from "../registry";
import { useArState } from "../store";
import { AR_BUTTON, AR_PRIMARY_BUTTON } from "./shared";

const RADIANS_PER_PIXEL = 0.01;

export function ModelWindow({ store }: ArWindowProps) {
  const { model } = useArState(store);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [unsupported, setUnsupported] = useState(false);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const rendererRef = useRef<ModelRenderer | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  /** Only the most recently chosen file may be shown. */
  const loadRef = useRef(0);
  const mesh = model?.mesh;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!mesh || !canvas) {
      return;
    }
    const renderer = createModelRenderer(canvas, mesh);
    rendererRef.current = renderer;
    setUnsupported(!renderer);
    const redraw = () => {
      const pose = store.getState().model;
      if (pose && canvas.clientWidth > 0) {
        renderer?.draw(pose);
      }
    };
    redraw();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(redraw);
    observer?.observe(canvas);
    return () => {
      observer?.disconnect();
      renderer?.dispose();
      rendererRef.current = null;
    };
  }, [mesh, store]);

  useEffect(() => {
    if (model) {
      rendererRef.current?.draw(model);
    }
  }, [model]);

  const load = async (file: File | undefined) => {
    if (!file) {
      return;
    }
    loadRef.current += 1;
    const run = loadRef.current;
    setMessage(null);
    setLoading(true);
    try {
      checkModelFile(file.name, file.size);
      const buffer = await file.arrayBuffer();
      const parsed = parseModel(file.name, buffer);
      if (loadRef.current === run) {
        store.setModel({ name: file.name, mesh: parsed });
      }
    } catch (err) {
      if (loadRef.current === run) {
        setMessage(err instanceof ModelError ? err.message : "Nie udało się odczytać pliku.");
      }
    } finally {
      if (loadRef.current === run) {
        setLoading(false);
      }
    }
  };

  const chooseFile = (e: MouseEvent) => {
    // The system file dialog opens only for a real click.
    if (e.detail === HAND_CLICK_DETAIL) {
      setMessage("Plik wybierz myszą albo przeciągnij go na to okno.");
      return;
    }
    inputRef.current?.click();
  };

  const start = useRef({ yaw: 0, pitch: 0 });
  const rotate = usePointerDrag({
    onStart: () => {
      const pose = store.getState().model;
      start.current = { yaw: pose?.yaw ?? 0, pitch: pose?.pitch ?? 0 };
    },
    onMove: (dx, dy) =>
      store.poseModel({
        yaw: start.current.yaw + dx * RADIANS_PER_PIXEL,
        pitch: start.current.pitch + dy * RADIANS_PER_PIXEL,
      }),
  });

  // Kept from the app, which would otherwise treat the file as a document to ask about.
  const acceptDrag = (e: DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    e.dataTransfer.dropEffect = "copy";
  };
  const drop = (e: DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    void load(e.dataTransfer.files[0]);
  };

  return (
    <div
      data-testid="ar-model-drop"
      onDragOver={acceptDrag}
      onDrop={drop}
      className="flex h-full flex-col gap-2 text-[13px]"
    >
      <input
        ref={inputRef}
        type="file"
        accept=".stl,.obj"
        aria-label="Plik modelu 3D"
        className="hidden"
        onChange={(e) => {
          void load(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      {model && !unsupported ? (
        <canvas
          ref={canvasRef}
          {...rotate}
          data-ar-canvas=""
          data-ar-zoom=""
          data-testid="ar-model-canvas"
          role="img"
          aria-label={`Model 3D ${model.name}`}
          onWheel={(e) => store.poseModel({ zoom: model.zoom * Math.exp(-e.deltaY / 800) })}
          className="min-h-0 w-full flex-1 cursor-grab touch-none active:cursor-grabbing"
        />
      ) : (
        <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-1.5 rounded-xl border border-dashed border-white/20 text-center text-white/60">
          {unsupported ? (
            <p role="alert">Ta karta graficzna lub przeglądarka nie obsługuje podglądu 3D.</p>
          ) : (
            <>
              <p>Upuść tu plik .stl lub .obj</p>
              <p className="text-xs text-white/45">Plik zostaje na tym komputerze.</p>
            </>
          )}
        </div>
      )}
      {message && (
        <p role="alert" className="text-[#F2C97D]">
          {message}
        </p>
      )}
      {model && !unsupported && (
        <p className="truncate text-xs text-white/60" title={model.name}>
          {model.name} · {model.mesh.triangles.toLocaleString("pl-PL")} trójkątów
        </p>
      )}
      <div className="flex gap-2">
        <button
          type="button"
          disabled={loading}
          onClick={chooseFile}
          className={`${model ? AR_BUTTON : AR_PRIMARY_BUTTON} flex-1`}
        >
          {loading ? "Wczytuję…" : model ? "Inny plik" : "Wybierz plik"}
        </button>
        {model && (
          <button
            type="button"
            onClick={() => {
              store.setModel(null);
              setUnsupported(false);
            }}
            className={`${AR_BUTTON} flex-1`}
          >
            Usuń model
          </button>
        )}
      </div>
    </div>
  );
}
