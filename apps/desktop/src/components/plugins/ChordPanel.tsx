import { useEffect, useRef, useState } from "react";
import { FIELD, SECONDARY_BUTTON } from "../settings/ui";
import { ChordPlayer } from "./chordPlayer";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";
import { useStopAudio } from "./useStopAudio";

type Mode = "chord" | "scale" | "progression";

interface Chord {
  name: string;
  midi: number[];
  notes: string[];
}

interface Key {
  major: string;
  minor: string;
  signs: number;
}

const FIRST = 60;
const KEYS = Array.from({ length: 24 }, (_, index) => FIRST + index);
const BLACK = new Set([1, 3, 6, 8, 10]);
const WHITE_WIDTH = 40;
const MODES: Array<{ id: Mode; label: string; second: string }> = [
  { id: "chord", label: "Akord", second: "quality" },
  { id: "scale", label: "Skala", second: "name" },
  { id: "progression", label: "Progresja", second: "pattern" },
];

const signs = (count: number) => (count === 0 ? "bez znaków" : count > 0 ? `${count}×♯` : `${-count}×♭`);

function Keyboard({ active, onPress }: { active: Set<number>; onPress: (midi: number) => void }) {
  let white = -1;
  const keys = KEYS.map((midi) => {
    const black = BLACK.has(midi % 12);
    if (!black) {
      white += 1;
    }
    return { midi, black, x: black ? (white + 1) * WHITE_WIDTH - 12 : white * WHITE_WIDTH };
  });
  const draw = ({ midi, black, x }: (typeof keys)[number]) => {
    const on = active.has(midi);
    return (
      <rect
        key={midi}
        role="button"
        aria-label={`Klawisz ${midi}`}
        aria-pressed={on}
        x={x + 1}
        y="1"
        width={black ? 24 : WHITE_WIDTH - 2}
        height={black ? 78 : 128}
        rx="4"
        fill={on ? "var(--color-accent-soft)" : black ? "#15161C" : "#E9E9EE"}
        stroke="#0A0B0E"
        className="cursor-pointer"
        onPointerDown={() => onPress(midi)}
      />
    );
  };
  return (
    <svg viewBox="0 0 560 130" aria-label="Klawiatura, dwie oktawy" className="block w-full">
      {keys.filter((key) => !key.black).map(draw)}
      {keys.filter((key) => key.black).map(draw)}
    </svg>
  );
}

function Circle({ keys, root, onChoose }: { keys: Key[]; root: string; onChoose: (key: Key) => void }) {
  return (
    <svg viewBox="-130 -130 260 260" role="group" aria-label="Koło kwintowe" className="mx-auto block w-64">
      {keys.map((key, index) => {
        const angle = (index * Math.PI) / 6;
        const at = (radius: number) => ({ x: Math.sin(angle) * radius, y: -Math.cos(angle) * radius });
        const chosen = key.major === root;
        return (
          <g
            key={key.major}
            role="button"
            aria-label={`${key.major} dur, ${key.minor}, ${signs(key.signs)}`}
            aria-pressed={chosen}
            className="cursor-pointer"
            onClick={() => onChoose(key)}
          >
            <circle cx={at(98).x} cy={at(98).y} r="23" fill={chosen ? "var(--color-accent)" : "rgba(255,255,255,0.07)"} />
            <text {...at(98)} dy="5" textAnchor="middle" fontSize="15" fill={chosen ? "var(--color-on-accent)" : "#F2F2F5"}>
              {key.major}
            </text>
            <text {...at(58)} dy="4" textAnchor="middle" fontSize="11" fill="rgba(242,242,245,0.6)">
              {key.minor}
            </text>
          </g>
        );
      })}
      <text y="4" textAnchor="middle" fontSize="11" fill="rgba(242,242,245,0.75)">
        {signs(keys.find((key) => key.major === root)?.signs ?? 0)}
      </text>
    </svg>
  );
}

export function ChordPanel(props: PluginPanelProps) {
  const { run, error } = usePluginTool(props);
  const [mode, setMode] = useState<Mode>("chord");
  const [root, setRoot] = useState("C");
  const [choice, setChoice] = useState<Record<Mode, string>>(() => {
    const first = (tool: Mode, arg: string) =>
      String(props.plugin.tools.find((item) => item.name === tool)?.args_schema?.properties?.[arg]?.default ?? "");
    return { chord: first("chord", "quality"), scale: first("scale", "name"), progression: first("progression", "pattern") };
  });
  const [steps, setSteps] = useState<Chord[]>([]);
  const [summary, setSummary] = useState("");
  const [shown, setShown] = useState(0);
  const [circle, setCircle] = useState<Key[]>([]);
  const player = useRef<ChordPlayer | null>(null);
  player.current ??= new ChordPlayer();

  useEffect(() => () => player.current?.stop(), []);
  useStopAudio(true, () => player.current?.stop());
  useEffect(() => void run<{ keys: Key[] }>("circle").then((found) => found && setCircle(found.keys)), [run]);

  const { second } = MODES.find((item) => item.id === mode)!;
  const chosen = choice[mode];
  useEffect(() => {
    let stale = false;
    void run<Chord & { chords?: Chord[]; summary: string }>(mode, { root, [second]: chosen }).then((found) => {
      if (found && !stale) {
        setSteps(found.chords ?? [found]);
        setSummary(found.summary);
        setShown(0);
      }
    });
    return () => {
      stale = true;
    };
  }, [chosen, mode, root, run, second]);

  const options = (tool: Mode, arg: string) =>
    props.plugin.tools.find((item) => item.name === tool)?.args_schema?.properties?.[arg]?.enum ?? [];
  const current = steps[Math.min(shown, steps.length - 1)];

  const playAll = () => {
    if (mode === "scale" && current) {
      player.current!.play(current.midi.map((note) => [note]), 0.3);
    } else {
      player.current!.play(steps.map((step) => step.midi), 0.9);
    }
  };

  return (
    <div data-testid="chord-panel" className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" aria-label="Tryb" className="flex gap-1">
          {MODES.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={item.id === mode}
              onClick={() => setMode(item.id)}
              className={`rounded-lg px-2.5 py-1.5 ${
                item.id === mode ? "bg-white/10 text-white" : "text-[#F2F2F5]/60 hover:bg-white/5"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
        <select aria-label="Dźwięk podstawowy" value={root} onChange={(e) => setRoot(e.target.value)} className={FIELD}>
          {options("chord", "root").map((note) => (
            <option key={note}>{note}</option>
          ))}
        </select>
        <select
          aria-label="Rodzaj"
          value={chosen}
          onChange={(e) => setChoice({ ...choice, [mode]: e.target.value })}
          className={FIELD}
        >
          {options(mode, second).map((item) => (
            <option key={item}>{item}</option>
          ))}
        </select>
        <button type="button" disabled={!current} onClick={playAll} className={SECONDARY_BUTTON}>
          Zagraj
        </button>
      </div>
      {error && <Notice>{error}</Notice>}
      {current && (
        <>
          <p data-testid="chord-summary" className="font-medium select-text">
            {summary}
          </p>
          {steps.length > 1 && (
            <div className="flex flex-wrap gap-1.5">
              {steps.map((step, index) => (
                <button
                  key={index}
                  type="button"
                  aria-pressed={index === shown}
                  title={step.notes.join(", ")}
                  onClick={() => {
                    setShown(index);
                    player.current!.play([step.midi], 0.9);
                  }}
                  className={`rounded-lg px-3 py-1.5 ${index === shown ? "bg-accent/30 text-white" : "bg-white/6"}`}
                >
                  {step.name}
                </button>
              ))}
            </div>
          )}
          <Keyboard active={new Set(current.midi)} onPress={(midi) => player.current!.play([[midi]], 0.6)} />
        </>
      )}
      {circle.length > 0 && <Circle keys={circle} root={root} onChoose={(key) => setRoot(key.major)} />}
    </div>
  );
}
