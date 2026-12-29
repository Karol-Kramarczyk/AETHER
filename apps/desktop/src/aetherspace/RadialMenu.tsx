import { useState, type ReactNode } from "react";
import {
  CameraIcon,
  CloseIcon,
  DockIcon,
  GridIcon,
  HandIcon,
  WatchIcon,
} from "../components/icons";
import type { Point } from "./handPointer";
import type { AetherSpaceWindowRegistry, ArSize } from "./registry";
import { PRESETS, useArState, type ArStore } from "./store";

const RADIUS = 216;
const RINGS = { hole: 48, inner: [54, 132], outer: [138, RADIUS] } as const;
const MARGIN = 8;

/** Where the menu fits: as close to the requested point as the scene edges allow. */
export function placeRadialMenu(at: Point, scene: ArSize): Point & { scale: number } {
  const scale = Math.min(1, (Math.min(scene.width, scene.height) - 2 * MARGIN) / (2 * RADIUS));
  const reach = RADIUS * scale + MARGIN;
  return {
    x: Math.min(Math.max(at.x, reach), scene.width - reach),
    y: Math.min(Math.max(at.y, reach), scene.height - reach),
    scale,
  };
}

/** Outline of one ring segment inside a square of 2×RADIUS, with a constant gap to its neighbours. */
function segmentPath([from, to]: readonly [number, number], start: number, end: number): string {
  const at = (radius: number, angle: number) =>
    `${(RADIUS + radius * Math.cos(angle)).toFixed(1)} ${(RADIUS + radius * Math.sin(angle)).toFixed(1)}`;
  const gap = (radius: number) => 2 / radius;
  return (
    `M${at(from, start + gap(from))}` +
    `A${from} ${from} 0 0 1 ${at(from, end - gap(from))}` +
    `L${at(to, end - gap(to))}` +
    `A${to} ${to} 0 0 0 ${at(to, start + gap(to))}Z`
  );
}

interface Item {
  id: string;
  label: string;
  icon?: ReactNode;
  /** Given for switches, which keep the menu open. */
  pressed?: boolean;
  disabled?: boolean;
  onSelect: () => void;
}

function Ring({ items, radii }: { items: Item[]; radii: readonly [number, number] }) {
  const step = (2 * Math.PI) / items.length;
  return items.map((item, index) => {
    const middle = -Math.PI / 2 + index * step;
    const radius = (radii[0] + radii[1]) / 2;
    return (
      <button
        key={item.id}
        type="button"
        data-ar-magnet=""
        data-testid={`ar-radial-${item.id}`}
        aria-pressed={item.pressed}
        disabled={item.disabled}
        onClick={item.onSelect}
        style={{ clipPath: `path("${segmentPath(radii, middle - step / 2, middle + step / 2)}")` }}
        className="aether-ar-segment absolute inset-0 text-[11px] text-white transition-colors disabled:text-white/35"
      >
        <span
          data-ar-magnet-core=""
          style={{
            left: RADIUS + radius * Math.cos(middle),
            top: RADIUS + radius * Math.sin(middle),
          }}
          className="absolute flex w-20 -translate-x-1/2 -translate-y-1/2 flex-col items-center gap-1 leading-tight"
        >
          {item.icon}
          {item.label}
        </span>
      </button>
    );
  });
}

interface RadialMenuProps {
  at: Point;
  store: ArStore;
  registry: AetherSpaceWindowRegistry;
  skeleton: { on: boolean; toggle: () => void; disabled: boolean };
  cameraOn: boolean;
  onStopCamera: () => void;
  onClose: () => void;
}

export function RadialMenu({ at, store, registry, skeleton, cameraOn, onStopCamera, onClose }: RadialMenuProps) {
  const { dockOpen, options, windows } = useArState(store);
  const [showPresets, setShowPresets] = useState(false);
  const { x, y, scale } = placeRadialMenu(at, store.getBounds());
  const andClose = (action: () => void) => () => {
    action();
    onClose();
  };

  const outer: Item[] = showPresets
    ? PRESETS.map(({ id, label }) => ({
        id: `preset-${id}`,
        label,
        icon: <GridIcon />,
        disabled: id === "reset" && windows.length === 0,
        onSelect: andClose(() => store.applyPreset(id)),
      }))
    : registry.list().map(({ id, label, icon: Icon }) => ({
        id: `window-${id}`,
        label,
        icon: <Icon />,
        onSelect: andClose(() => store.open(id, { x, y })),
      }));
  const inner: Item[] = [
    {
      id: "dock",
      label: dockOpen ? "Ukryj dock" : "Pokaż dock",
      icon: <DockIcon />,
      pressed: dockOpen,
      onSelect: () => store.setDockOpen(!dockOpen),
    },
    {
      id: "presets",
      label: "Układy",
      icon: <GridIcon />,
      pressed: showPresets,
      onSelect: () => setShowPresets(!showPresets),
    },
    {
      id: "skeleton",
      label: "Szkielet",
      icon: <HandIcon />,
      pressed: skeleton.on,
      disabled: skeleton.disabled,
      onSelect: skeleton.toggle,
    },
    {
      id: "wrist",
      label: "Wrist HUD",
      icon: <WatchIcon />,
      pressed: options.wristHud,
      onSelect: () => store.setOption("wristHud", !options.wristHud),
    },
    {
      id: "camera",
      label: "Zatrzymaj kamerę",
      icon: <CameraIcon />,
      disabled: !cameraOn,
      onSelect: andClose(onStopCamera),
    },
  ];

  return (
    <div
      role="group"
      aria-label="Menu promieniowe"
      data-ar-ui=""
      data-ar-radial=""
      data-testid="ar-radial-menu"
      style={{
        left: x - RADIUS,
        top: y - RADIUS,
        width: 2 * RADIUS,
        height: 2 * RADIUS,
        transform: scale < 1 ? `scale(${scale})` : undefined,
      }}
      className="aether-ar-radial absolute rounded-full"
    >
      <div aria-hidden="true" className="aether-ar-glass absolute inset-0 rounded-full border border-white/12" />
      <Ring items={inner} radii={RINGS.inner} />
      <Ring items={outer} radii={RINGS.outer} />
      <button
        type="button"
        data-ar-magnet=""
        aria-label="Zamknij menu"
        onClick={onClose}
        style={{ width: 2 * RINGS.hole, height: 2 * RINGS.hole }}
        className="aether-ar-target absolute top-1/2 left-1/2 flex -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-black/50 text-white/80 hover:bg-white/15 hover:text-white"
      >
        <CloseIcon />
      </button>
    </div>
  );
}
