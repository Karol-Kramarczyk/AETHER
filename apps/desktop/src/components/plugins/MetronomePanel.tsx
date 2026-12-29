import { useEffect, useRef, useState } from "react";
import { errorText } from "../../services/errors";
import { onNativeEvent } from "../../services/tauriBridge";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON, SliderField, ToggleRow } from "../settings/ui";
import { addTap, beatsIn, clampBpm, MAX_BPM, METERS, MetronomeEngine, MIN_BPM, savedRhythm, type Meter } from "./metronome";
import { Notice } from "./pluginInfo";
import type { PluginPanelProps } from "./usePluginTool";

export function MetronomePanel({ plugin, transport }: PluginPanelProps) {
  const [engine] = useState(() => new MetronomeEngine());
  const [bpm, setBpm] = useState(100);
  const [meter, setMeter] = useState<Meter>("4/4");
  const [accent, setAccent] = useState(true);
  const [volume, setVolume] = useState(60);
  const [running, setRunning] = useState(false);
  const [beat, setBeat] = useState<number | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const tapsRef = useRef<number[]>([]);

  Object.assign(engine, { bpm, meter, accent, volume: volume / 100 });

  useEffect(() => {
    let cancelled = false;
    void transport.getPluginConfig?.(plugin.id).then(
      (config) => {
        if (!cancelled) {
          const saved = savedRhythm(config);
          setBpm(saved.bpm);
          setMeter(saved.meter);
        }
      },
      () => undefined // the defaults stay
    );
    return () => {
      cancelled = true;
    };
  }, [plugin.id, transport]);

  useEffect(() => {
    if (!running) {
      return;
    }
    let frame = 0;
    const follow = () => {
      setBeat(engine.currentBeat());
      frame = requestAnimationFrame(follow);
    };
    follow();
    const stop = () => setRunning(false);
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" || (e.key === "F9" && e.ctrlKey && e.altKey)) {
        stop();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    const unsubscribe = onNativeEvent("aether://kill-switch", stop);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("keydown", onKeyDown, true);
      unsubscribe();
      engine.stop();
      setBeat(null);
    };
  }, [engine, running]);

  const toggle = () => {
    if (running) {
      setRunning(false);
      return;
    }
    try {
      engine.start();
      setError(null);
      setRunning(true);
    } catch {
      setError("Nie udało się uruchomić dźwięku.");
    }
  };

  const save = async () => {
    try {
      await transport.savePluginConfig!(plugin.id, { bpm, meter });
      setMessage("Zapisano jako domyślne.");
      setError(null);
    } catch (err) {
      setError(errorText(err, "Nie udało się zapisać tempa."));
    }
  };

  return (
    <div data-testid="metronome-panel" className="space-y-4">
      <div className="flex items-center justify-center gap-3 py-2" aria-hidden="true">
        {Array.from({ length: beatsIn(meter) }, (_, index) => (
          <span
            key={index}
            className={`rounded-full ${index === 0 && accent ? "h-6 w-6" : "h-4 w-4"} ${
              beat === index ? (index === 0 && accent ? "bg-white" : "bg-[#7B3FE4]") : "bg-white/12"
            }`}
          />
        ))}
      </div>
      <p className="text-center text-3xl font-semibold tabular-nums">
        {bpm} <span className="text-sm font-normal text-[#F2F2F5]/55">BPM</span>
      </p>
      <SliderField
        id="metronome-bpm"
        testId="metronome-bpm"
        label="Tempo"
        valueLabel={`${bpm} BPM`}
        min={MIN_BPM}
        max={MAX_BPM}
        step={1}
        value={bpm}
        onChange={(next) => setBpm(clampBpm(next))}
      />
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" data-testid="metronome-toggle" onClick={toggle} className={PRIMARY_BUTTON}>
          {running ? "Stop" : "Start"}
        </button>
        <button
          type="button"
          onClick={() => {
            const next = addTap(tapsRef.current, performance.now());
            tapsRef.current = next.taps;
            if (next.bpm) {
              setBpm(next.bpm);
            }
          }}
          className={SECONDARY_BUTTON}
        >
          Tap Tempo
        </button>
        <select
          aria-label="Metrum"
          value={meter}
          onChange={(e) => setMeter(e.target.value as Meter)}
          className={FIELD}
        >
          {METERS.map((item) => (
            <option key={item}>{item}</option>
          ))}
        </select>
        {transport.savePluginConfig && (
          <button type="button" onClick={() => void save()} className={`${SECONDARY_BUTTON} ml-auto`}>
            Zapamiętaj tempo
          </button>
        )}
      </div>
      <ToggleRow label="Akcent na pierwszą miarę" checked={accent} onChange={setAccent} />
      <SliderField
        id="metronome-volume"
        label="Głośność"
        valueLabel={`${volume}%`}
        min={0}
        max={100}
        step={5}
        value={volume}
        onChange={setVolume}
      />
      {error ? <Notice>{error}</Notice> : message && <Notice tone="info">{message}</Notice>}
    </div>
  );
}
