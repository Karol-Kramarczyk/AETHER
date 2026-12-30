import { useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import type { DemoRequest } from "../services/demoTrigger";
import { getLanguage } from "../services/i18n";
import type { OrbPanelSide } from "../types/system";
import { AuditCard, ConsentCard, MatrixCard, RefusalCard, ShieldCard, StepsTile, TelemetryCard } from "./cards";
import { runDemo, type DemoHost, type DemoItem, type DemoView } from "./director";

interface DemoStageProps {
  request: DemoRequest;
  /** False after the end or an interruption: what was shown stays, nothing runs. */
  live: boolean;
  /** Survives a change of the view. */
  memory: { current: DemoView | null };
  transport: AetherTransport;
  host: DemoHost;
  voice: boolean;
  orbSide: OrbPanelSide;
  onEnd: () => void;
}

export default function DemoStage({ request, live, memory, transport, host, voice, orbSide, onEnd }: DemoStageProps) {
  const [view, setView] = useState<DemoView | null>(memory.current);
  const [language] = useState(getLanguage);
  const decideRef = useRef<(approved: boolean) => void>(() => undefined);
  const endRef = useRef<HTMLDivElement | null>(null);
  // The run is started once; later renders of the application must not restart it.
  const latest = useRef({ transport, host, voice, onEnd });
  latest.current = { transport, host, voice, onEnd };

  useEffect(() => {
    if (!live) {
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    void runDemo({
      transport: latest.current.transport,
      host: {
        orb: (state, label) => latest.current.host.orb(state, label),
        skin: (skin) => latest.current.host.skin(skin),
        sound: (kind) => latest.current.host.sound(kind),
      },
      language,
      mode: request.mode,
      voice: latest.current.voice,
      signal,
      show: (next) => {
        memory.current = next;
        setView(next);
      },
      decision: () => new Promise((resolve) => (decideRef.current = resolve)),
    })
      .catch(() => undefined)
      .finally(() => !signal.aborted && latest.current.onEnd());
    return () => controller.abort();
  }, [language, live, memory, request]);

  // The newest line is always in sight, unless the reader has scrolled away.
  useEffect(() => {
    const scroller = endRef.current?.closest<HTMLElement>("[data-testid=chat-scroll]");
    if (live && scroller) {
      scroller.scrollTop = scroller.scrollHeight;
    }
  }, [live, view]);

  const item = (entry: DemoItem) => {
    const { script, snapshot } = view!;
    switch (entry.kind) {
      case "text":
        return (
          <p className="flex flex-wrap items-baseline gap-2 text-sm leading-relaxed">
            <span>{entry.text.slice(0, entry.shown)}</span>
            {entry.language && (
              <span data-testid="demo-language" className="aether-tile-enter rounded-full border border-accent/50 px-2 text-[11px] text-accent-text">
                {entry.language.toUpperCase()} → {language.toUpperCase()}
              </span>
            )}
          </p>
        );
      case "telemetry":
        return <TelemetryCard system={snapshot!.system!} labels={script.labels} />;
      case "audit":
        return <AuditCard snapshot={snapshot!} lit={entry.lit} spoke={view!.spoke} labels={script.labels} />;
      case "shield":
        return <ShieldCard redaction={snapshot!.redaction!} masked={entry.masked} labels={script.labels} />;
      case "refusal":
        return <RefusalCard r4={snapshot!.r4!} labels={script.labels} />;
      case "consent":
        return (
          <ConsentCard
            phase={live || entry.phase === "approved" ? entry.phase : "denied"}
            labels={script.labels}
            onDecide={(approved) => decideRef.current(approved)}
          />
        );
      case "matrix":
        return <MatrixCard rows={live ? entry.rows : script.matrixRows.length} script={script} />;
    }
  };

  return (
    <section data-no-i18n data-testid="demo-stage" data-act={view?.act ?? 0} data-live={live} className="@container w-full space-y-5">
      <div data-message-role="user" className="flex justify-end">
        <p className="max-w-[82%] rounded-2xl border border-edge bg-tint/8 px-4 py-2.5 text-sm leading-relaxed break-words whitespace-pre-wrap">
          {request.command}
        </p>
      </div>
      {view?.steps && <StepsTile command={view.script.labels.steps} steps={view.steps} script={view.script} fromLeft={orbSide === "left"} />}
      {view?.items.map((entry, index) => (
        <div key={index}>{item(entry)}</div>
      ))}
      <div ref={endRef} />
    </section>
  );
}
