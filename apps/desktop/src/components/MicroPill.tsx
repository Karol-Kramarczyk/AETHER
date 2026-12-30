import { useEffect, useState } from "react";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";

export type PillTone = "busy" | "ok" | "warn" | "danger" | "info";

export interface PillItem {
  id: string;
  tone: PillTone;
  text: string;
  /** Short number shown after the text, e.g. finished steps. */
  detail?: string;
  /** A short reply: shown whole, not cut to one or two lines. */
  whole?: boolean;
  /** Urgent news is announced by a screen reader at once. */
  urgent?: boolean;
  /** Disappears by itself after this time. */
  ttl?: number;
  /** At most two. */
  actions?: Array<{ label: string; ariaLabel?: string; run: () => void }>;
}

const DOT: Record<PillTone, string> = {
  busy: "bg-accent",
  ok: "bg-ok",
  warn: "bg-warn",
  danger: "bg-danger",
  info: "bg-info",
};

/** Leaves out items whose time has passed, until they are taken off the list and added again. */
export function useCurrentPills(items: PillItem[]): PillItem[] {
  const [gone, setGone] = useState<ReadonlySet<string>>(new Set());
  const ids = JSON.stringify(items.map((item) => item.id));
  useEffect(() => {
    const listed = new Set(JSON.parse(ids) as string[]);
    setGone((prev) => ([...prev].every((id) => listed.has(id)) ? prev : new Set([...prev].filter((id) => listed.has(id)))));
  }, [ids]);
  const pills = items.filter((item) => !gone.has(item.id));
  const timed = JSON.stringify(pills.filter((item) => item.ttl).map((item) => [item.id, item.ttl]));
  useEffect(() => {
    const timers = (JSON.parse(timed) as Array<[string, number]>).map(([id, ttl]) =>
      window.setTimeout(() => setGone((prev) => new Set(prev).add(id)), ttl)
    );
    return () => timers.forEach((timer) => window.clearTimeout(timer));
  }, [timed]);
  return pills;
}

function PillRow({ item, line = false }: { item: PillItem; line?: boolean }) {
  return (
    <>
      <span aria-hidden="true" className={`h-1.5 w-1.5 shrink-0 rounded-full ${DOT[item.tone]}`} />
      <span className={`min-w-0 flex-1 leading-snug ${item.whole ? "line-clamp-6 break-words whitespace-pre-line" : line ? "truncate" : "line-clamp-2 break-words"}`} title={item.text}>
        {item.text}
      </span>
      {item.detail && <span className="shrink-0 text-muted tabular-nums">{item.detail}</span>}
      {item.actions?.map((action) => (
        <button
          key={action.label}
          type="button"
          aria-label={action.ariaLabel}
          onClick={action.run}
          className="shrink-0 rounded-full bg-tint/10 px-2 py-0.5 text-[11px] hover:bg-tint/20"
        >
          {action.label}
        </button>
      ))}
    </>
  );
}

/** The one visible message next to the Orb; the others wait behind the `+N` counter. */
export function MicroPill({
  items,
  side = "right",
  line = false,
  rest = items.length - 1,
  onMore,
  moreOpen = false,
}: {
  items: PillItem[];
  /** Direction in which the pill leaves the Orb. */
  side?: "left" | "right";
  /** Keep the text in one line. */
  line?: boolean;
  /** Number of messages hidden behind the counter. */
  rest?: number;
  onMore: () => void;
  moreOpen?: boolean;
}) {
  const item = items[0];
  if (!item) {
    return null;
  }
  return (
    <div
      key={item.id}
      role={item.urgent ? "alert" : "status"}
      data-testid="micro-pill"
      data-tone={item.tone}
      className={`aether-float aether-slide-${side} pointer-events-auto flex w-fit max-w-[240px] items-center gap-2 rounded-xl px-2.5 py-1.5 text-xs text-fg`}
    >
      <PillRow item={item} line={line} />
      {rest > 0 && (
        <button
          type="button"
          data-testid="micro-pill-more"
          aria-label={`Pokaż pozostałe: ${rest}`}
          aria-expanded={moreOpen}
          onClick={onMore}
          className="shrink-0 text-[11px] text-muted tabular-nums hover:text-fg"
        >
          +{rest}
        </button>
      )}
    </div>
  );
}

export function PillList({ items }: { items: PillItem[] }) {
  return (
    <ul data-testid="micro-pill-list" className="space-y-2 text-xs">
      {items.length === 0 && <li className="text-muted">Nic nie czeka.</li>}
      {items.map((item) => (
        <li key={item.id} className="flex items-center gap-2">
          <PillRow item={item} />
        </li>
      ))}
    </ul>
  );
}

/** News of the main window: one main pill, one helper above it and the rest behind the counter. */
export function PillStack({ items, side = "right" }: { items: PillItem[]; side?: "left" | "right" }) {
  const pills = useCurrentPills(items);
  const [wantsList, setWantsList] = useState(false);
  const rest = pills.slice(2);
  const listOpen = wantsList && rest.length > 0;
  useEscapeLayer(listOpen, ESC.menu, () => setWantsList(false));
  const show = (own: PillItem[], hidden: number) => (
    <MicroPill items={own} side={side} line rest={hidden} moreOpen={listOpen} onMore={() => setWantsList(!listOpen)} />
  );
  return (
    <div className={`relative flex min-w-0 flex-col gap-1.5 ${side === "left" ? "items-start" : "items-end"}`}>
      {show(pills.slice(1, 2), 0)}
      {show(pills.slice(0, 1), rest.length)}
      {listOpen && (
        <div
          className={`aether-tile-enter pointer-events-auto absolute top-full z-40 mt-1.5 w-60 rounded-xl border border-edge-strong bg-menu p-3 ${side === "left" ? "left-0" : "right-0"}`}
        >
          <PillList items={rest} />
        </div>
      )}
    </div>
  );
}
