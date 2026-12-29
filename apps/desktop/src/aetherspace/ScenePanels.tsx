import type { KeyboardEvent, PointerEvent } from "react";
import { usePointerDrag } from "./pointerDrag";
import { MAX_DIMMER, PRESETS, useArState, type ArStore } from "./store";

const PANEL = "aether-ar-glass rounded-2xl border border-white/12 p-2";

/** A slider that can also be dragged with a pinch, unlike the native one. */
function DimmerSlider({ store }: { store: ArStore }) {
  const { dimmer } = useArState(store).options;
  const set = (value: number) =>
    store.setOption("dimmer", Math.round(Math.min(MAX_DIMMER, Math.max(0, value))));
  const follow = (e: PointerEvent<HTMLElement>) => {
    const { left, width } = e.currentTarget.getBoundingClientRect();
    set(((e.clientX - left) / (width || 1)) * MAX_DIMMER);
  };
  const drag = usePointerDrag({ onStart: follow, onMove: (_dx, _dy, e) => follow(e) });
  const onKeyDown = (e: KeyboardEvent) => {
    const step = { ArrowRight: 5, ArrowUp: 5, ArrowLeft: -5, ArrowDown: -5 }[e.key];
    if (step) {
      e.preventDefault();
      set(store.getState().options.dimmer + step);
    }
  };
  return (
    <div className="px-2 pt-2">
      <p className="flex justify-between text-xs">
        <span>Przyciemnienie tła</span>
        <span className="text-white/60 tabular-nums">{dimmer}%</span>
      </p>
      <div
        {...drag}
        role="slider"
        tabIndex={0}
        aria-label="Przyciemnienie tła"
        aria-valuemin={0}
        aria-valuemax={MAX_DIMMER}
        aria-valuenow={dimmer}
        data-ar-handle="slider"
        data-testid="ar-dimmer"
        onKeyDown={onKeyDown}
        className="aether-ar-target flex h-11 cursor-pointer touch-none items-center rounded-lg"
      >
        <span className="relative h-1.5 w-full rounded-full bg-white/15">
          <span
            style={{ width: `${(dimmer / MAX_DIMMER) * 100}%` }}
            className="absolute inset-y-0 left-0 rounded-full bg-[#7B3FE4]"
          />
          <span
            style={{ left: `${(dimmer / MAX_DIMMER) * 100}%` }}
            className="absolute top-1/2 h-5 w-5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white"
          />
        </span>
      </div>
    </div>
  );
}

export function PresetsPanel({ store, onDone }: { store: ArStore; onDone: () => void }) {
  const { windows } = useArState(store);
  return (
    <div data-testid="ar-presets-panel" className={`${PANEL} flex flex-wrap justify-center gap-1.5`}>
      {PRESETS.map(({ id, label }) => (
        <button
          key={id}
          type="button"
          disabled={id === "reset" && windows.length === 0}
          onClick={() => {
            store.applyPreset(id);
            onDone();
          }}
          className="aether-ar-target h-11 rounded-xl bg-white/8 px-4 text-xs font-medium transition hover:bg-white/15 disabled:opacity-40"
        >
          {label}
        </button>
      ))}
    </div>
  );
}

interface ViewPanelProps {
  store: ArStore;
  /** Preferences kept by the backend. */
  camera: { mirror: boolean; show_skeleton: boolean };
  disabled: boolean;
  onChangeCamera: (change: { mirror?: boolean; show_skeleton?: boolean }) => void;
}

export function ViewPanel({ store, camera, disabled, onChangeCamera }: ViewPanelProps) {
  const { options } = useArState(store);
  const switches = [
    {
      label: "Odbicie lustrzane",
      on: camera.mirror,
      disabled,
      toggle: () => onChangeCamera({ mirror: !camera.mirror }),
    },
    {
      label: "Pokaż szkielet",
      on: camera.show_skeleton,
      disabled,
      toggle: () => onChangeCamera({ show_skeleton: !camera.show_skeleton }),
    },
    {
      label: "Wygodny zasięg dłoni",
      title: "Do krawędzi sceny dosięgniesz bez wychodzenia dłonią z kadru",
      on: options.comfortZone,
      toggle: () => store.setOption("comfortZone", !options.comfortZone),
    },
    {
      label: "Wrist HUD",
      title: "Unieś otwartą dłoń przy bocznej krawędzi obrazu",
      on: options.wristHud,
      toggle: () => store.setOption("wristHud", !options.wristHud),
    },
    {
      label: "Dźwięk kliknięcia",
      on: options.clickSound,
      toggle: () => store.setOption("clickSound", !options.clickSound),
    },
  ];
  return (
    <div data-testid="ar-view-panel" className={`${PANEL} w-72`}>
      {switches.map((item) => (
        <button
          key={item.label}
          type="button"
          role="switch"
          aria-checked={item.on}
          title={item.title}
          disabled={item.disabled}
          onClick={item.toggle}
          className="aether-ar-target flex h-11 w-full items-center justify-between rounded-xl px-2 text-left text-xs transition hover:bg-white/8 disabled:opacity-40"
        >
          {item.label}
          <span
            aria-hidden="true"
            className={`h-6 w-10 rounded-full p-1 transition ${item.on ? "bg-[#7B3FE4]" : "bg-white/20"}`}
          >
            <span className={`block h-4 w-4 rounded-full bg-white transition ${item.on ? "translate-x-4" : ""}`} />
          </span>
        </button>
      ))}
      <DimmerSlider store={store} />
    </div>
  );
}
