import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { FIELD, SECONDARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

const EVENTS = ["3x3", "2x2", "Pyraminx", "Megaminx"];
/** Hold the space bar this long before the timer may start, as on a real cubing timer. */
const HOLD_MS = 300;

interface Session {
  count: number;
  single: string | null;
  best: string | null;
  ao5: string | null;
  ao12: string | null;
  solves: Array<{ number: number; time: string; penalty: string; scramble: string }>;
}

export function formatSolve(milliseconds: number): string {
  const centiseconds = Math.floor(milliseconds / 10);
  const minutes = Math.floor(centiseconds / 6000);
  const rest = ((centiseconds % 6000) / 100).toFixed(2);
  return minutes > 0 ? `${minutes}:${rest.padStart(5, "0")}` : rest;
}

export function CubePanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [event, setEvent] = useState(EVENTS[0]);
  const [scramble, setScramble] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [phase, setPhase] = useState<"idle" | "holding" | "ready" | "running">("idle");
  const [shown, setShown] = useState("0.00");
  const [last, setLast] = useState<{ seconds: number; scramble: string; penalty: string } | null>(null);
  const areaRef = useRef<HTMLDivElement | null>(null);
  const startedRef = useRef(0);

  const newScramble = useCallback(async () => {
    const next = await run<{ scramble: string }>("scramble", { event });
    if (next) {
      setScramble(next.scramble);
    }
  }, [event, run]);

  const update = useCallback((next: Session | null) => next && setSession(next), []);

  useEffect(() => {
    setLast(null);
    setSession(null);
    void newScramble();
    void run<Session>("session", { event }).then(update);
  }, [event, newScramble, run, update]);

  useEffect(() => areaRef.current?.focus(), []);

  useEffect(() => {
    if (phase === "holding") {
      const timer = window.setTimeout(() => setPhase("ready"), HOLD_MS);
      return () => window.clearTimeout(timer);
    }
    if (phase === "running") {
      let frame = 0;
      const tick = () => {
        setShown(formatSolve(performance.now() - startedRef.current));
        frame = requestAnimationFrame(tick);
      };
      tick();
      return () => cancelAnimationFrame(frame);
    }
  }, [phase]);

  const finish = async () => {
    const milliseconds = performance.now() - startedRef.current;
    setPhase("idle");
    setShown(formatSolve(milliseconds));
    const solve = { seconds: Math.max(0.01, Math.floor(milliseconds / 10) / 100), scramble };
    const saved = await run<Session>("save_time", { event, ...solve, penalty: "none" });
    if (saved) {
      setSession(saved);
      setLast({ ...solve, penalty: "none" });
    }
    await newScramble();
  };

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.target instanceof HTMLSelectElement || e.ctrlKey || e.altKey) {
      return;
    }
    if (phase === "running") {
      if (e.key !== "Escape") {
        e.preventDefault();
        void finish();
      }
    } else if (e.code === "Space") {
      e.preventDefault(); // also keeps a focused button from being pressed
      if (!e.repeat && phase === "idle" && !busy) {
        setPhase("holding");
      }
    }
  };
  const onKeyUp = (e: KeyboardEvent) => {
    if (e.code !== "Space" || e.target instanceof HTMLSelectElement) {
      return;
    }
    e.preventDefault();
    if (phase === "ready") {
      startedRef.current = performance.now();
      setLast(null);
      setPhase("running");
    } else if (phase === "holding") {
      setPhase("idle");
    }
  };

  const setPenalty = async (penalty: string) => {
    if (!last || !(await run<Session>("undo", { event }))) {
      return;
    }
    const saved = await run<Session>("save_time", { event, seconds: last.seconds, scramble: last.scramble, penalty });
    if (saved) {
      setSession(saved);
      setLast({ ...last, penalty });
    }
  };

  const idle = phase === "idle";
  return (
    <div
      ref={areaRef}
      tabIndex={-1}
      data-testid="cube-panel"
      onKeyDown={onKeyDown}
      onKeyUp={onKeyUp}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget) && phase !== "running") {
          setPhase("idle");
        }
      }}
      className="space-y-4 focus:outline-none"
    >
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Układanka"
          value={event}
          disabled={!idle}
          onChange={(e) => {
            setEvent(e.target.value);
            areaRef.current?.focus();
          }}
          className={FIELD}
        >
          {EVENTS.map((item) => (
            <option key={item}>{item}</option>
          ))}
        </select>
        <button type="button" disabled={busy || !idle} onClick={() => void newScramble()} className={SECONDARY_BUTTON}>
          Inne mieszanie
        </button>
      </div>
      <p
        data-testid="cube-scramble"
        className={`text-center font-mono leading-relaxed whitespace-pre-line select-text ${
          event === "Megaminx" ? "text-[11px]" : "text-sm"
        }`}
      >
        {scramble || "…"}
      </p>
      <div className="py-3 text-center">
        <p
          data-testid="cube-time"
          className={`text-5xl font-semibold tabular-nums ${
            phase === "ready" ? "text-[#7FDAB3]" : phase === "holding" ? "text-[#F2C97D]" : ""
          }`}
        >
          {phase === "holding" || phase === "ready" ? "0.00" : shown}
        </p>
        <p className="mt-2 text-[#F2F2F5]/55">
          {phase === "running"
            ? "Dowolny klawisz zatrzymuje stoper"
            : phase === "ready"
              ? "Puść spację, aby zacząć"
              : "Przytrzymaj spację"}
        </p>
      </div>
      {last && idle && (
        <div className="flex justify-center gap-2">
          {[
            ["none", "OK"],
            ["+2", "+2"],
            ["dnf", "DNF"],
          ].map(([penalty, label]) => (
            <button
              key={penalty}
              type="button"
              aria-pressed={last.penalty === penalty}
              disabled={busy || last.penalty === penalty}
              onClick={() => void setPenalty(penalty)}
              className={SECONDARY_BUTTON}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      <dl className="grid grid-cols-4 gap-2 text-center">
        {(
          [
            ["Ostatni", session?.single],
            ["Najlepszy", session?.best],
            ["Ao5", session?.ao5],
            ["Ao12", session?.ao12],
          ] as const
        ).map(([label, value]) => (
          <div key={label} className="rounded-lg bg-white/4 p-2">
            <dt className="text-[11px] text-[#F2F2F5]/55">{label}</dt>
            <dd className="mt-0.5 font-medium tabular-nums">{value ?? "–"}</dd>
          </div>
        ))}
      </dl>
      {session && session.count > 0 && (
        <div className="space-y-2">
          <p className="leading-relaxed text-[#F2F2F5]/70 tabular-nums">
            {session.solves.map((solve) => solve.time + (solve.penalty === "+2" ? "+" : "")).join("  ·  ")}
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy || !idle}
              onClick={() => {
                setLast(null);
                void run<Session>("undo", { event }).then(update);
              }}
              className={SECONDARY_BUTTON}
            >
              Usuń ostatni czas
            </button>
            <button
              type="button"
              disabled={busy || !idle}
              onClick={() => {
                setLast(null);
                void run<Session>("undo", { event, whole_session: true }).then(update);
              }}
              className={SECONDARY_BUTTON}
            >
              Nowa sesja
            </button>
          </div>
        </div>
      )}
      {error && <Notice>{error}</Notice>}
    </div>
  );
}
