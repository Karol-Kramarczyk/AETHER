import type { ReactNode } from "react";

export const PRIMARY_BUTTON =
  "rounded-lg bg-accent px-3.5 py-2 text-xs font-medium text-on-accent transition hover:bg-accent-hover disabled:opacity-45";
export const SECONDARY_BUTTON =
  "rounded-lg border border-edge bg-tint/5 px-3.5 py-2 text-xs font-medium text-fg/90 transition hover:border-edge-strong hover:bg-tint/10 disabled:opacity-45";
export const DANGER_BUTTON =
  "rounded-lg border border-danger/40 bg-danger/10 px-3.5 py-2 text-xs font-medium text-danger-text transition hover:bg-danger/20 disabled:opacity-45";
export const FIELD =
  "rounded-lg border border-edge bg-canvas px-3 py-2 text-xs text-fg placeholder:text-muted focus:border-accent focus:outline-none focus-visible:outline-none disabled:opacity-50";

export type Health = "ok" | "warn" | "off";

const HEALTH_DOT: Record<Health, string> = {
  ok: "bg-ok",
  warn: "bg-warn",
  off: "bg-tint/25",
};

const HEALTH_BADGE: Record<Health, string> = {
  ok: "bg-ok/12 text-ok-text",
  warn: "bg-warn/12 text-warn-text",
  off: "bg-tint/6 text-muted",
};

export function StatusDot({ health }: { health: Health }) {
  return <span aria-hidden="true" className={`block h-1.5 w-1.5 shrink-0 rounded-full ${HEALTH_DOT[health]}`} />;
}

export function Badge({
  health,
  testId,
  children,
}: {
  health: Health;
  testId?: string;
  children: ReactNode;
}) {
  return (
    <span
      data-testid={testId}
      className={`shrink-0 rounded-full px-2.5 py-1 text-[11px] font-medium ${HEALTH_BADGE[health]}`}
    >
      {children}
    </span>
  );
}

export function Card({
  title,
  description,
  badge,
  testId,
  children,
}: {
  title: string;
  description?: ReactNode;
  badge?: ReactNode;
  testId?: string;
  children?: ReactNode;
}) {
  return (
    <section
      data-testid={testId}
      className="aether-card bg-surface p-6 text-xs text-fg"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold">{title}</h2>
          {description && (
            <p className="mt-1 leading-relaxed text-muted">{description}</p>
          )}
        </div>
        {badge}
      </div>
      {children && <div className="mt-5 divide-y divide-edge *:py-4 *:first:pt-0 *:last:pb-0">{children}</div>}
    </section>
  );
}

/** Label + description on the left, control on the right. */
export function Row({
  label,
  description,
  children,
}: {
  label: ReactNode;
  description?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div className="min-w-0">
        <p className="font-medium">{label}</p>
        {description && (
          <p className="mt-0.5 leading-relaxed text-muted">{description}</p>
        )}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

export function Switch({
  checked,
  label,
  disabled,
  testId,
  onChange,
}: {
  checked: boolean;
  label: string;
  disabled?: boolean;
  testId?: string;
  onChange: (next: boolean) => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      data-testid={testId}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full disabled:opacity-45 ${
        checked ? "bg-accent" : "bg-tint/15"
      }`}
    >
      <span
        className={`inline-block h-3.5 w-3.5 rounded-full transition-transform ${
          checked ? "translate-x-[18px] bg-on-accent" : "translate-x-[3px] bg-fg"
        }`}
      />
    </button>
  );
}

export function ToggleRow({
  label,
  ariaLabel,
  description,
  checked,
  disabled,
  testId,
  onChange,
}: {
  label: string;
  ariaLabel?: string;
  description?: ReactNode;
  checked: boolean;
  disabled?: boolean;
  testId?: string;
  onChange: (next: boolean) => void;
}) {
  return (
    <Row label={label} description={description}>
      <Switch checked={checked} label={ariaLabel ?? label} testId={testId} disabled={disabled} onChange={onChange} />
    </Row>
  );
}

export function SliderField({
  id,
  label,
  ariaLabel,
  valueLabel,
  valueTestId,
  testId,
  min,
  max,
  step,
  value,
  disabled,
  onChange,
}: {
  id: string;
  label: string;
  ariaLabel?: string;
  valueLabel: string;
  valueTestId?: string;
  testId?: string;
  min: number;
  max: number;
  step: number;
  value: number;
  disabled?: boolean;
  onChange: (next: number) => void;
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between">
        <label htmlFor={id} className="font-medium">
          {label}
        </label>
        <span data-testid={valueTestId} className="tabular-nums text-muted">
          {valueLabel}
        </span>
      </div>
      <input
        id={id}
        type="range"
        aria-label={ariaLabel ?? label}
        data-testid={testId}
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full accent-accent"
      />
    </div>
  );
}

export function StatusTile({
  testId,
  label,
  status,
  ok,
  detail,
}: {
  testId?: string;
  label: string;
  status: string;
  ok: boolean;
  detail?: string | null;
}) {
  return (
    <div data-testid={testId} className="rounded-lg bg-tint/4 p-3">
      <p className="text-[11px] text-muted">{label}</p>
      <p className="mt-1 flex items-center gap-2 font-medium">
        <StatusDot health={ok ? "ok" : "warn"} />
        {status}
      </p>
      {detail && <p className="mt-1 text-[11px] leading-relaxed text-muted">{detail}</p>}
    </div>
  );
}

export function DataList({ items }: { items: Array<[string, ReactNode]> }) {
  return (
    <dl className="space-y-2">
      {items.map(([term, value]) => (
        <div key={term} className="flex flex-wrap justify-between gap-x-4 gap-y-0.5">
          <dt className="text-muted">{term}</dt>
          <dd className="min-w-0 text-right break-all tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
