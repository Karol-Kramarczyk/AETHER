import type { ReactNode } from "react";

export const PRIMARY_BUTTON =
  "rounded-lg bg-[#7B3FE4] px-3.5 py-2 text-xs font-medium text-white transition hover:bg-[#8B55EA] disabled:opacity-45";
export const SECONDARY_BUTTON =
  "rounded-lg border border-white/12 bg-white/5 px-3.5 py-2 text-xs font-medium text-[#F2F2F5]/90 transition hover:border-white/25 hover:bg-white/10 disabled:opacity-45";
export const DANGER_BUTTON =
  "rounded-lg border border-[#E05A6D]/40 bg-[#E05A6D]/10 px-3.5 py-2 text-xs font-medium text-[#F4A6B0] transition hover:bg-[#E05A6D]/20 disabled:opacity-45";
export const FIELD =
  "rounded-lg border border-white/12 bg-[#0B0C10] px-3 py-2 text-xs text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:border-[#7B3FE4] focus:outline-none disabled:opacity-50";

export type Health = "ok" | "warn" | "off";

const HEALTH_DOT: Record<Health, string> = {
  ok: "bg-[#5AC89A]",
  warn: "bg-[#E5A93C]",
  off: "bg-white/25",
};

const HEALTH_BADGE: Record<Health, string> = {
  ok: "bg-[#5AC89A]/12 text-[#7FDAB3]",
  warn: "bg-[#E5A93C]/12 text-[#F2C97D]",
  off: "bg-white/6 text-[#F2F2F5]/60",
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
      className="rounded-xl border border-white/8 bg-[#111217] p-5 text-xs text-[#F2F2F5]"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold">{title}</h2>
          {description && (
            <p className="mt-1 leading-relaxed text-[#F2F2F5]/60">{description}</p>
          )}
        </div>
        {badge}
      </div>
      {children && <div className="mt-4 space-y-4">{children}</div>}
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
          <p className="mt-0.5 leading-relaxed text-[#F2F2F5]/55">{description}</p>
        )}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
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
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={ariaLabel ?? label}
        data-testid={testId}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative inline-flex h-6 w-11 items-center rounded-full transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#7B3FE4] disabled:opacity-45 ${
          checked ? "bg-[#7B3FE4]" : "bg-white/15"
        }`}
      >
        <span
          className={`inline-block h-4 w-4 rounded-full bg-white transition-transform ${
            checked ? "translate-x-6" : "translate-x-1"
          }`}
        />
      </button>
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
        <span data-testid={valueTestId} className="tabular-nums text-[#F2F2F5]/60">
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
        className="w-full accent-[#7B3FE4]"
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
    <div data-testid={testId} className="rounded-lg bg-white/4 p-3">
      <p className="text-[11px] text-[#F2F2F5]/55">{label}</p>
      <p className="mt-1 flex items-center gap-2 font-medium">
        <StatusDot health={ok ? "ok" : "warn"} />
        {status}
      </p>
      {detail && <p className="mt-1 text-[11px] leading-relaxed text-[#F2F2F5]/50">{detail}</p>}
    </div>
  );
}

export function DataList({ items }: { items: Array<[string, ReactNode]> }) {
  return (
    <dl className="space-y-2">
      {items.map(([term, value]) => (
        <div key={term} className="flex flex-wrap justify-between gap-x-4 gap-y-0.5">
          <dt className="text-[#F2F2F5]/55">{term}</dt>
          <dd className="min-w-0 text-right break-all tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
