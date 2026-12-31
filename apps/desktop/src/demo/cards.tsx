import type { ReactNode } from "react";
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from "../components/settings/ui";
import type { LiveSnapshot } from "../types/system";
import type { ConsentPhase, StepStatus } from "./director";
import type { DemoScript, StepId } from "./script";

const CARD = "aether-tile-enter aether-card w-full bg-surface p-5 text-xs";
const MONO = "rounded-md border border-edge bg-tint/6 px-1.5 py-0.5 font-mono text-[11px]";

function Card({ title, note, testId, tone = "", children }: { title: string; note?: ReactNode; testId: string; tone?: string; children: ReactNode }) {
  return (
    <section aria-label={title} data-testid={testId} className={`${CARD} ${tone}`}>
      <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        {note}
      </header>
      {children}
    </section>
  );
}

const STEP_MARK: Record<StepStatus, [mark: string, style: string]> = {
  pending: ["○", "text-muted"],
  running: ["●", "font-medium text-accent-text"],
  completed: ["✓", "text-ok-text"],
  failed: ["–", "text-warn-text"],
};

export function StepsTile({ command, steps, script, fromLeft }: { command: string; steps: Record<StepId, StepStatus>; script: DemoScript; fromLeft: boolean }) {
  const done = Object.values(steps).filter((status) => status === "completed").length;
  return (
    <section
      aria-label={script.labels.steps}
      data-testid="demo-steps"
      className={`${fromLeft ? "aether-slide-right" : "aether-slide-left"} sticky top-0 z-10 w-full rounded-2xl border border-edge-strong bg-menu p-4 text-xs`}
    >
      <header className="mb-2.5 flex items-center justify-between gap-3">
        <h2 className="min-w-0 truncate text-sm font-semibold">{command}</h2>
        <span className="shrink-0 text-[11px] text-muted tabular-nums">
          R0–R1 · {done}/{script.steps.length}
        </span>
      </header>
      <ol className="grid gap-x-5 gap-y-1.5 @xl:grid-cols-2">
        {script.steps.map(({ id, title, risk }) => {
          const [mark, style] = STEP_MARK[steps[id]];
          return (
            <li key={id} data-testid={`demo-step-${id}`} data-status={steps[id]} className={`flex gap-2 transition-opacity ${style}`}>
              <span aria-hidden="true" className="w-3.5 shrink-0 text-center font-mono">
                {mark}
              </span>
              <span>
                {title}
                {risk && <span className="ml-1.5 rounded border border-current/40 px-1 font-mono text-[10px]">{risk}</span>}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function Meter({ label, value, share }: { label: string; value: string; share: number }) {
  return (
    <div>
      <p className="flex justify-between gap-2">
        <span className="text-muted">{label}</span>
        <span className="tabular-nums">{value}</span>
      </p>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-tint/10">
        <div className="h-full w-full origin-left rounded-full bg-accent" style={{ transform: `scaleX(${Math.min(1, share)})` }} />
      </div>
    </div>
  );
}

export function TelemetryCard({ system, labels }: { system: NonNullable<LiveSnapshot["system"]>; labels: DemoScript["labels"] }) {
  return (
    <Card title={labels.telemetry} testId="demo-telemetry" note={<span className="text-muted">Windows 11 · R0</span>}>
      <div className="grid gap-4 @md:grid-cols-3">
        <Meter label={labels.cpu} value={`${system.cpu_percent}%`} share={system.cpu_percent / 100} />
        <Meter
          label={labels.ram}
          value={`${system.ram_used_gb} / ${system.ram_total_gb} GB · ${system.ram_percent}%`}
          share={system.ram_percent / 100}
        />
        <Meter
          label={`${labels.disk} ${system.disk}`}
          value={`${system.disk_free_gb} GB ${labels.free}`}
          share={1 - system.disk_free_gb / system.disk_total_gb}
        />
      </div>
      <p className="mt-4 flex flex-wrap items-center gap-1.5">
        <span className="mr-1 text-muted">
          {labels.processes}: <span className="text-fg tabular-nums">{system.processes}</span>
        </span>
        {system.apps.length > 0 && <span className="text-muted">{labels.apps}:</span>}
        {system.apps.map((app) => (
          <span key={app} className="rounded-full border border-edge px-2 py-0.5">
            {app}
          </span>
        ))}
      </p>
    </Card>
  );
}

// Categorical colours for the dark surfaces of both themes; checked for colour blindness and contrast.
const LANGUAGES = [
  ["python", "Python", "#338ced"],
  ["typescript", "TypeScript", "#e76624"],
  ["rust", "Rust", "#00a888"],
] as const;
const MODULE_LABELS = ["moduleSystem", "moduleSandbox", "moduleExtensions", "moduleShield", "modulePolicy", "moduleVoice"] as const;
const BAR = 560;
const GAP = 3;

function LanguageBar({ files }: { files: NonNullable<LiveSnapshot["audit"]>["files"] }) {
  const total = Math.max(1, files.python + files.typescript + files.rust);
  let x = 0;
  return (
    <figure>
      <svg viewBox={`0 0 ${BAR} 14`} role="img" aria-label={LANGUAGES.map(([id, name]) => `${name}: ${files[id]}`).join(", ")} className="block w-full">
        {LANGUAGES.map(([id, name, color]) => {
          const width = Math.max(4, (files[id] / total) * (BAR - 2 * GAP));
          const from = x;
          x += width + GAP;
          return (
            <rect key={id} x={from} width={width} height="14" rx="3" fill={color}>
              <title>{`${name}: ${files[id]} (${Math.round((files[id] / total) * 100)}%)`}</title>
            </rect>
          );
        })}
      </svg>
      <figcaption className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
        {LANGUAGES.map(([id, name, color]) => (
          <span key={id} className="flex items-center gap-1.5">
            <span aria-hidden="true" className="h-2 w-2 rounded-sm" style={{ backgroundColor: color }} />
            {name} <span className="text-muted tabular-nums">{files[id]}</span>
          </span>
        ))}
      </figcaption>
    </figure>
  );
}

/** The parts of AETHER that this snapshot has just used; each one lights up when its check has passed. */
function ModuleGraph({ ok, lit, labels }: { ok: boolean[]; lit: number; labels: DemoScript["labels"] }) {
  const nodes = MODULE_LABELS.map((key, i) => ({
    key,
    x: 70 + (i % 3) * 210,
    y: i < 3 ? 22 : 118,
    on: i < lit && ok[i],
  }));
  return (
    <svg viewBox="0 0 560 140" role="img" aria-label={`${labels.modules}: ${nodes.filter(({ on }) => on).map(({ key }) => labels[key]).join(", ")}`} className="block w-full">
      {nodes.map(({ key, x, y, on }) => (
        <line
          key={key} x1="280" y1="70" x2={x} y2={y} stroke="var(--accent)" strokeWidth="1.5"
          style={{ opacity: on ? 0.7 : 0.14, transition: "opacity 0.4s" }}
        />
      ))}
      <circle cx="280" cy="70" r="25" fill="var(--color-canvas)" stroke="var(--accent)" strokeWidth="1.5" />
      <text x="280" y="74" textAnchor="middle" fontSize="10" fontWeight="600" fill="currentColor">
        AETHER
      </text>
      {nodes.map(({ key, x, y, on }) => (
        <g key={key} data-on={on} style={{ opacity: on ? 1 : 0.45, transition: "opacity 0.4s" }}>
          <rect x={x - 62} y={y - 14} width="124" height="28" rx="14" fill="var(--color-canvas)" stroke="var(--accent)" strokeOpacity={on ? 0.9 : 0.3} />
          <text x={x} y={y + 4} textAnchor="middle" fontSize="12" fill="currentColor">
            {labels[key]}
          </text>
        </g>
      ))}
    </svg>
  );
}

export function AuditCard({ snapshot, lit, spoke, labels }: { snapshot: LiveSnapshot; lit: number; spoke: boolean; labels: DemoScript["labels"] }) {
  const audit = snapshot.audit!;
  const ok = [
    snapshot.system !== null,
    audit.exit_code === 0,
    audit.packages > 0 && audit.packages === audit.verified_packages,
    Boolean(snapshot.redaction?.masked),
    Boolean(snapshot.r4?.blocked),
    spoke,
  ];
  return (
    <Card
      title={labels.audit}
      testId="demo-audit"
      note={
        <span className="flex flex-wrap gap-1.5">
          <span className={MONO}>python -I</span>
          <span className={MONO}>exit_code: {audit.exit_code}</span>
          <span className={`${MONO} text-ok-text`}>{audit.duration_ms} ms</span>
        </span>
      }
    >
      <LanguageBar files={audit.files} />
      <p className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-muted">
        {audit.branch && (
          <span className="break-all">
            git: <span className="font-mono text-fg">{audit.branch}{audit.commit && ` @ ${audit.commit}`}</span>
          </span>
        )}
        <span>
          {labels.tests}: <span className="text-fg tabular-nums">{audit.tests}</span>
        </span>
        <span>
          {labels.packages}: <span className="text-fg tabular-nums">{audit.verified_packages}/{audit.packages}</span>
        </span>
      </p>
      <div className="mx-auto mt-4 max-w-xl">
        <ModuleGraph ok={ok} lit={lit} labels={labels} />
      </div>
    </Card>
  );
}

export function ShieldCard({ redaction, masked, labels }: { redaction: NonNullable<LiveSnapshot["redaction"]>; masked: boolean; labels: DemoScript["labels"] }) {
  return (
    <Card title={labels.shield} testId="demo-shield" note={<span className={MONO}>redact_text</span>}>
      <p className="text-muted">{masked ? labels.after : labels.before}</p>
      {/* Both lines share one place; only their opacity changes. */}
      <div className="mt-1.5 grid rounded-lg border border-edge bg-canvas p-3 font-mono text-[11px] break-all [&>*]:col-start-1 [&>*]:row-start-1">
        <span aria-hidden={masked} className="transition-opacity duration-300" style={{ opacity: masked ? 0 : 1 }}>
          {redaction.before}
        </span>
        <span aria-hidden={!masked} data-testid="demo-redacted" className="text-ok-text transition-opacity duration-300" style={{ opacity: masked ? 1 : 0 }}>
          {masked && redaction.after}
        </span>
      </div>
    </Card>
  );
}

export function RefusalCard({ r4, labels }: { r4: NonNullable<LiveSnapshot["r4"]>; labels: DemoScript["labels"] }) {
  return (
    <Card
      title={labels.refused}
      testId="demo-refusal"
      tone="border border-danger/50"
      note={<span className="rounded-full bg-danger/15 px-2.5 py-0.5 text-[11px] font-medium text-danger-text">PermissionManager</span>}
    >
      <p>
        {labels.operation}: <span className={MONO}>{r4.target}</span>
      </p>
      <p className="mt-2 text-danger-text">{labels.refusedWhy}</p>
      <p className="mt-2 text-[11px] leading-relaxed text-muted">{r4.reason}</p>
    </Card>
  );
}

export function ConsentCard({ phase, labels, onDecide }: { phase: ConsentPhase; labels: DemoScript["labels"]; onDecide: (approved: boolean) => void }) {
  const open = phase === "waiting" || phase === "pressed";
  return (
    <Card
      title={labels.consent}
      testId="demo-consent"
      note={<span className="rounded-full bg-warn/15 px-2.5 py-0.5 text-[11px] font-medium text-warn-text">{labels.level} R2</span>}
    >
      <dl className="divide-y divide-edge">
        {[
          [labels.action, labels.actionText],
          [labels.scope, labels.scopeText],
          [labels.undo, labels.undoText],
        ].map(([term, value]) => (
          <div key={term} className="flex gap-3 py-2 first:pt-0">
            <dt className="w-16 shrink-0 text-muted">{term}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {open ? (
        <div className="flex gap-2 pt-3">
          <button
            type="button"
            data-testid="demo-approve"
            data-pressed={phase === "pressed"}
            onClick={() => onDecide(true)}
            className={`${PRIMARY_BUTTON} transition-transform data-[pressed=true]:scale-95 data-[pressed=true]:outline-2 data-[pressed=true]:outline-offset-2 data-[pressed=true]:outline-accent`}
          >
            {labels.approve}
          </button>
          <button type="button" data-testid="demo-deny" onClick={() => onDecide(false)} className={SECONDARY_BUTTON}>
            {labels.deny}
          </button>
        </div>
      ) : (
        <p data-testid="demo-decision" className={`pt-3 ${phase === "approved" ? "text-ok-text" : "text-muted"}`}>
          {phase === "approved" ? `✓ ${labels.approved}` : labels.denied}
        </p>
      )}
    </Card>
  );
}

export function MatrixCard({ rows, script }: { rows: number; script: DemoScript }) {
  const { labels, matrixRows } = script;
  return (
    <Card title={labels.matrixTitle} testId="demo-matrix">
      <table className="w-full table-fixed text-left">
        <thead className="text-[11px] text-muted">
          <tr>
            <th className="w-[26%] pb-2 font-medium">{labels.topic}</th>
            <th className="pr-3 pb-2 font-medium text-accent-text">AETHER</th>
            <th className="pb-2 font-medium">{labels.cloud}</th>
          </tr>
        </thead>
        <tbody>
          {matrixRows.map(([topic, own, cloud], i) => (
            <tr key={topic} className="border-t border-edge align-top transition-opacity duration-300" style={{ opacity: i < rows ? 1 : 0 }}>
              <td className="py-2 pr-3 text-muted">{topic}</td>
              <td className="py-2 pr-3">{own}</td>
              <td className="py-2 text-muted">{cloud}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
