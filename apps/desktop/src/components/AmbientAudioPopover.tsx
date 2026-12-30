import { useEffect, useState } from "react";
import { AMBIENT_PRESETS, ambientAudio, type AmbientPreset } from "../services/ambientAudio";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from "./settings/ui";

export interface AmbientAudioPopoverProps {
  onClose: () => void;
}

/** Pure Web Audio focus sound popover (zero files, zero GPU load, muted by Esc / Kill-Switch / Stop). */
export function AmbientAudioPopover({ onClose }: AmbientAudioPopoverProps) {
  const [state, setState] = useState(() => ambientAudio.getState());

  useEffect(() => ambientAudio.subscribe(() => setState(ambientAudio.getState())), []);

  useEscapeLayer(true, ESC.menu, () => {
    if (state.playing) {
      ambientAudio.stop();
    }
    onClose();
  });

  return (
    <section
      aria-label="Dźwięki skupienia"
      data-testid="ambient-audio-popover"
      className="aether-float aether-tile-enter w-full max-w-sm space-y-3 rounded-2xl p-4 text-xs text-fg"
    >
      <header className="flex items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">Dźwięki skupienia</h3>
          <p className="text-[11px] text-muted">Web Audio API · 0 plików · Esc lub Kill-Switch wycisza</p>
        </div>
        <button type="button" onClick={onClose} className={SECONDARY_BUTTON}>
          Zamknij
        </button>
      </header>

      <div className="grid grid-cols-2 gap-1.5" role="radiogroup" aria-label="Rodzaj dźwięku skupienia">
        {AMBIENT_PRESETS.map((item) => {
          const active = state.preset === item.id;
          return (
            <button
              key={item.id}
              type="button"
              role="radio"
              aria-checked={active}
              data-testid={`ambient-preset-${item.id}`}
              onClick={() => ambientAudio.setPreset(item.id as AmbientPreset)}
              className={`rounded-xl border px-2.5 py-2 text-left transition ${
                active ? "border-accent/55 bg-accent/15 text-fg" : "border-edge bg-surface text-muted hover:text-fg"
              }`}
            >
              <span className="block font-medium text-fg">{item.label}</span>
              <span className="block truncate text-[10px] text-muted">{item.hint}</span>
            </button>
          );
        })}
      </div>

      <label className="block space-y-1">
        <div className="flex justify-between text-[11px] text-muted">
          <span>Głośność</span>
          <span className="tabular-nums text-fg">{Math.round(state.volume * 100)}%</span>
        </div>
        <input
          type="range"
          min={0}
          max={100}
          step={5}
          aria-label="Głośność dźwięków skupienia"
          data-testid="ambient-volume-slider"
          value={Math.round(state.volume * 100)}
          onChange={(e) => ambientAudio.setVolume(Number(e.target.value) / 100)}
          className="w-full accent-accent"
        />
      </label>

      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          data-testid="ambient-toggle-btn"
          onClick={() => ambientAudio.toggle()}
          className={PRIMARY_BUTTON}
        >
          {state.playing ? "Pauza" : "Odtwarzaj"}
        </button>
        {state.playing && (
          <button
            type="button"
            data-testid="ambient-stop-btn"
            onClick={() => ambientAudio.stop()}
            className={SECONDARY_BUTTON}
          >
            Stop
          </button>
        )}
      </div>
    </section>
  );
}
