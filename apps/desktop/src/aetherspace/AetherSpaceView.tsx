import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { CameraIcon, GridIcon, StopIcon } from "../components/icons";
import { ApiClientError, type AetherTransport } from "../services/apiClient";
import type { AetherSpaceFrame, AetherSpaceSettings, AetherSpaceStatus } from "../types/system";
import { ArWindowFrame } from "./ArWindowFrame";
import { HandPointerController, toScene, type HandCursor } from "./handPointer";
import type { AetherSpaceWindowRegistry, ArContext } from "./registry";
import { useArState, type ArStore } from "./store";

const HAND_BONES: Array<[number, number]> = [
  [0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11],
  [11, 12], [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [17, 18], [18, 19], [19, 20], [0, 17],
];
const MAX_CURSORS = 2;

type CameraState = "off" | "starting" | "on";

interface AetherSpaceViewProps {
  transport: AetherTransport;
  store: ArStore;
  registry: AetherSpaceWindowRegistry;
  context: Omit<ArContext, "transport" | "cameraOn">;
  onTriggerKillSwitch: () => void;
}

function drawSkeleton(
  canvas: HTMLCanvasElement,
  frame: AetherSpaceFrame | null,
  mirror: boolean
): void {
  const { clientWidth: width, clientHeight: height } = canvas;
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    return;
  }
  ctx.clearRect(0, 0, width, height);
  ctx.lineWidth = 2;
  ctx.lineCap = "round";
  ctx.strokeStyle = "rgba(255, 255, 255, 0.45)";
  ctx.fillStyle = "rgba(255, 255, 255, 0.8)";
  for (const hand of frame?.hands ?? []) {
    const points = hand.landmarks.map((p) => toScene(p, frame!, { width, height }, mirror));
    ctx.beginPath();
    for (const [from, to] of HAND_BONES) {
      ctx.moveTo(points[from].x, points[from].y);
      ctx.lineTo(points[to].x, points[to].y);
    }
    ctx.stroke();
    for (const { x, y } of points) {
      ctx.beginPath();
      ctx.arc(x, y, 2.5, 0, Math.PI * 2);
      ctx.fill();
    }
  }
}

function ToolbarButton({
  pressed,
  onClick,
  disabled,
  children,
}: {
  pressed?: boolean;
  onClick: () => void;
  disabled?: boolean;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      disabled={disabled}
      onClick={onClick}
      className={`aether-ar-target flex h-10 items-center gap-2 rounded-xl px-3 text-xs font-medium whitespace-nowrap transition disabled:opacity-40 ${
        pressed ? "bg-white/15 text-white" : "text-white/70 hover:bg-white/10 hover:text-white"
      }`}
    >
      {children}
    </button>
  );
}

export function AetherSpaceView({
  transport,
  store,
  registry,
  context,
  onTriggerKillSwitch,
}: AetherSpaceViewProps) {
  const { windows, dockOpen } = useArState(store);
  const [status, setStatus] = useState<AetherSpaceStatus | null>(null);
  const [camera, setCamera] = useState<CameraState>("off");
  const [message, setMessage] = useState<{ kind: "error" | "info"; text: string } | null>(null);

  const sceneRef = useRef<HTMLDivElement | null>(null);
  const pictureRef = useRef<HTMLImageElement | null>(null);
  const skeletonRef = useRef<HTMLCanvasElement | null>(null);
  const cursorRefs = useRef<Array<HTMLDivElement | null>>([]);
  const pointersRef = useRef<HandPointerController | null>(null);
  /** Odd while the camera is (being) switched on; results of an older run are ignored. */
  const runRef = useRef(0);

  const settings = status?.settings;
  const settingsRef = useRef<AetherSpaceSettings | undefined>(settings);
  settingsRef.current = settings;

  // --- scene size ------------------------------------------------------------------------------

  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) {
      return;
    }
    const measure = () => store.setBounds({ width: scene.clientWidth, height: scene.clientHeight });
    measure();
    if (typeof ResizeObserver === "undefined") {
      return;
    }
    const observer = new ResizeObserver(measure);
    observer.observe(scene);
    return () => observer.disconnect();
  }, [store]);

  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) {
      return;
    }
    const controller = new HandPointerController({
      scene,
      onPalmHold: () => store.setDockOpen(!store.getState().dockOpen),
      onPinchPair: (id) => {
        const origin = store.getState().windows.find((win) => win.id === id);
        return origin ? (factor) => store.scaleFrom(origin, factor) : null;
      },
    });
    pointersRef.current = controller;
    return () => controller.reset();
  }, [store]);

  // --- frames (drawn straight to the DOM: React must not re-render 30 times a second) ------------

  const showCursors = useCallback((cursors: HandCursor[]) => {
    cursorRefs.current.forEach((element, index) => {
      if (!element) {
        return;
      }
      const cursor = cursors[index];
      element.style.opacity = cursor ? "1" : "0";
      if (cursor) {
        element.style.transform = `translate(${cursor.x}px, ${cursor.y}px)`;
        element.style.setProperty("--hold", String(cursor.hold));
        element.dataset.pinched = String(cursor.pinched);
      }
    });
  }, []);

  const showFrame = useCallback(
    (frame: AetherSpaceFrame | null) => {
      const mirror = settingsRef.current?.mirror ?? true;
      const picture = pictureRef.current;
      if (picture) {
        if (frame?.jpeg) {
          picture.src = `data:image/jpeg;base64,${frame.jpeg}`;
        } else if (!frame) {
          picture.removeAttribute("src");
        }
        picture.style.opacity = frame ? "1" : "0";
      }
      if (skeletonRef.current) {
        const visible = settingsRef.current?.show_skeleton ?? true;
        drawSkeleton(skeletonRef.current, visible ? frame : null, mirror);
      }
      if (frame) {
        showCursors(pointersRef.current?.update(frame, mirror, performance.now()) ?? []);
      } else {
        pointersRef.current?.reset();
        showCursors([]);
      }
    },
    [showCursors]
  );

  // --- camera: started only by the button below, stopped by every way out ------------------------

  const stopCamera = useCallback(async () => {
    const wasOn = runRef.current % 2 === 1;
    if (!wasOn) {
      return;
    }
    runRef.current += 1;
    setCamera("off");
    setMessage((prev) => (prev?.kind === "info" ? null : prev));
    showFrame(null);
    try {
      const next = await transport.stopAetherSpace?.();
      if (next) {
        setStatus(next);
      }
    } catch {
      setMessage({
        kind: "error",
        text: "Backend nie potwierdził wyłączenia kamery. Wyłączy się sama po 5 sekundach bez podglądu.",
      });
    }
  }, [showFrame, transport]);

  const followFrames = useCallback(
    async (run: number) => {
      let after = 0;
      while (runRef.current === run) {
        const response = await transport.getAetherSpaceFrame!(after);
        if (runRef.current !== run) {
          return;
        }
        if (!response.running) {
          // Kill-Switch, a takeover by Hand Steering, or an unplugged camera.
          runRef.current += 1;
          setCamera("off");
          showFrame(null);
          setMessage(response.error ? { kind: "error", text: response.error } : null);
          return;
        }
        if (response.frame) {
          after = response.frame.seq;
          showFrame(response.frame);
        }
      }
    },
    [showFrame, transport]
  );

  const startCamera = useCallback(async () => {
    if (runRef.current % 2 === 1 || !transport.startAetherSpace || !transport.getAetherSpaceFrame) {
      return;
    }
    runRef.current += 1;
    const run = runRef.current;
    setCamera("starting");
    setMessage(null);
    try {
      const started = await transport.startAetherSpace();
      if (runRef.current !== run) {
        // Left or stopped while the camera was still opening (unless it was switched on again).
        if (runRef.current % 2 === 0) {
          await transport.stopAetherSpace?.();
        }
        return;
      }
      setStatus(started);
      if (!started.running) {
        runRef.current += 1;
        setCamera("off");
        setMessage({
          kind: "error",
          text: started.error ?? started.availability_reason ?? "Nie udało się włączyć kamery.",
        });
        return;
      }
      setCamera("on");
      if (started.notice) {
        setMessage({ kind: "info", text: started.notice });
      }
      await followFrames(run);
    } catch (err) {
      if (runRef.current === run) {
        await stopCamera();
        setMessage({
          kind: "error",
          text: err instanceof ApiClientError ? err.message : "Połączenie z kamerą zostało przerwane.",
        });
      }
    }
  }, [followFrames, stopCamera, transport]);

  useEffect(() => {
    let cancelled = false;
    transport
      .getAetherSpaceStatus?.()
      .then((next) => {
        if (!cancelled) {
          setStatus((prev) => prev ?? next);
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [transport]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        void stopCamera();
      }
    };
    const onVisibility = () => {
      if (document.hidden) {
        void stopCamera();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("keydown", onKeyDown, true);
      document.removeEventListener("visibilitychange", onVisibility);
      void stopCamera();
    };
  }, [stopCamera]);

  const updateSettings = async (payload: Partial<AetherSpaceSettings>) => {
    try {
      const next = await transport.updateAetherSpaceSettings?.(payload);
      if (next) {
        setStatus(next);
      }
    } catch (err) {
      setMessage({
        kind: "error",
        text: err instanceof ApiClientError ? err.message : "Nie udało się zapisać ustawienia.",
      });
    }
  };

  // --- render ------------------------------------------------------------------------------------

  const cameraOn = camera === "on";
  const fullContext = useMemo<ArContext>(
    () => ({ ...context, transport, cameraOn }),
    [context, transport, cameraOn]
  );
  const topZ = Math.max(0, ...windows.map((win) => win.z));
  const mirror = settings?.mirror ?? true;
  const showSkeleton = settings?.show_skeleton ?? true;

  return (
    <div
      ref={sceneRef}
      data-testid="aetherspace-scene"
      data-camera={camera}
      className="aether-space relative isolate min-h-0 min-w-0 flex-1 overflow-hidden bg-[#07080A] text-white"
    >
      <img
        ref={pictureRef}
        alt=""
        draggable={false}
        data-testid="aetherspace-picture"
        style={{ opacity: 0, transform: mirror ? "scaleX(-1)" : undefined }}
        className="pointer-events-none absolute inset-0 h-full w-full object-cover select-none"
      />
      <canvas
        ref={skeletonRef}
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 h-full w-full"
      />

      {!cameraOn && (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-4 px-6 pb-10 text-center">
          <p className="text-lg font-medium">
            {camera === "starting" ? "Włączam kamerę…" : "Kamera jest wyłączona"}
          </p>
          <p className="max-w-md text-[13px] leading-relaxed text-white/60">
            Obraz jest analizowany tylko na tym komputerze i nigdzie nie jest zapisywany. Okna
            możesz też obsługiwać myszą, bez kamery.
          </p>
          {camera === "off" && (
            <button
              type="button"
              data-testid="aetherspace-start-btn"
              disabled={!context.backendOnline || !transport.startAetherSpace}
              onClick={() => void startCamera()}
              className="flex h-12 items-center gap-2.5 rounded-xl bg-[#7B3FE4] px-6 text-sm font-medium transition hover:bg-[#8B55EA] disabled:opacity-40"
            >
              <CameraIcon /> Włącz kamerę
            </button>
          )}
        </div>
      )}

      <div className="pointer-events-none absolute inset-0 isolate *:pointer-events-auto">
        {windows.map((win) => {
          const definition = registry.get(win.id);
          if (!definition) {
            return null;
          }
          const Content = definition.component;
          return (
            <ArWindowFrame
              key={win.id}
              store={store}
              definition={definition}
              window={win}
              active={win.z === topZ}
            >
              <Content store={store} context={fullContext} />
            </ArWindowFrame>
          );
        })}
      </div>

      <div className="pointer-events-none absolute inset-x-3 top-3 flex flex-col items-center gap-2 *:pointer-events-auto">
        <div
          role="toolbar"
          aria-label="Sterowanie AetherSpace"
          className="aether-ar-glass flex max-w-full items-center gap-1 overflow-x-auto rounded-2xl border border-white/12 p-1 [scrollbar-width:none]"
        >
          <ToolbarButton
            pressed={cameraOn}
            disabled={camera === "starting" || !context.backendOnline}
            onClick={() => void (cameraOn ? stopCamera() : startCamera())}
          >
            <CameraIcon /> {cameraOn ? "Wyłącz kamerę" : "Włącz kamerę"}
          </ToolbarButton>
          <ToolbarButton
            pressed={mirror}
            disabled={!settings}
            onClick={() => void updateSettings({ mirror: !mirror })}
          >
            Odbicie
          </ToolbarButton>
          <ToolbarButton
            pressed={showSkeleton}
            disabled={!settings}
            onClick={() => void updateSettings({ show_skeleton: !showSkeleton })}
          >
            Pokaż szkielet
          </ToolbarButton>
          <ToolbarButton disabled={windows.length === 0} onClick={() => store.arrange()}>
            <GridIcon /> Ułóż okna
          </ToolbarButton>
          <button
            type="button"
            data-testid="aetherspace-stop-btn"
            title="Kill-Switch: wyłącza kamerę i zatrzymuje wszystkie zadania (Ctrl+Alt+F9)"
            onClick={() => {
              void stopCamera();
              onTriggerKillSwitch();
            }}
            className="aether-ar-target flex h-10 items-center gap-2 rounded-xl bg-[#E05A6D]/20 px-3.5 text-xs font-semibold text-[#F9C3CA] transition hover:bg-[#E05A6D]/35"
          >
            <StopIcon /> STOP
          </button>
        </div>
        {message && (
          <button
            type="button"
            role={message.kind === "error" ? "alert" : "status"}
            title="Ukryj"
            onClick={() => setMessage(null)}
            className={`aether-ar-glass max-w-xl rounded-xl border px-4 py-2.5 text-[13px] ${
              message.kind === "error"
                ? "border-[#E05A6D]/40 text-[#F9C3CA]"
                : "border-white/12 text-white/85"
            }`}
          >
            {message.text}
          </button>
        )}
      </div>

      <div className="pointer-events-none absolute inset-x-3 bottom-3 flex justify-center *:pointer-events-auto">
        <div
          role="toolbar"
          aria-label="Okna AR"
          data-testid="aetherspace-dock"
          className="aether-ar-glass flex max-w-full items-center gap-1 overflow-x-auto rounded-2xl border border-white/12 p-1.5 [scrollbar-width:none]"
        >
          {dockOpen &&
            registry.list().map(({ id, label, icon: Icon }) => {
              const open = store.isOpen(id);
              return (
                <button
                  key={id}
                  type="button"
                  aria-pressed={open}
                  data-testid={`ar-dock-${id}`}
                  onClick={() => store.toggle(id)}
                  className={`aether-ar-target flex h-14 w-[76px] shrink-0 flex-col items-center justify-center gap-1 rounded-xl text-[11px] transition ${
                    open ? "bg-[#7B3FE4]/35 text-white" : "text-white/70 hover:bg-white/10 hover:text-white"
                  }`}
                >
                  <Icon />
                  {label}
                </button>
              );
            })}
          <button
            type="button"
            aria-expanded={dockOpen}
            title="Otwarta dłoń przytrzymana przez chwilę robi to samo"
            onClick={() => store.setDockOpen(!dockOpen)}
            className={`aether-ar-target shrink-0 rounded-xl px-4 text-xs text-white/60 transition hover:bg-white/10 hover:text-white ${
              dockOpen ? "h-14" : "h-10"
            }`}
          >
            {dockOpen ? "Zwiń" : "Pokaż okna"}
          </button>
        </div>
      </div>

      {Array.from({ length: MAX_CURSORS }, (_, index) => (
        <div
          key={index}
          ref={(element) => {
            cursorRefs.current[index] = element;
          }}
          aria-hidden="true"
          data-testid="aetherspace-cursor"
          className="aether-hand-cursor"
          style={{ opacity: 0 }}
        />
      ))}
    </div>
  );
}
