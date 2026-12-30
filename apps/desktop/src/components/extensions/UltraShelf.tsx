import type { ExtensionCatalogItem, XPStats } from "../../types/system";

const SOURCES: Record<string, string> = {
  task: "Ukończone zadanie",
  routine: "Ukończona rutyna",
  focus: "Sesja skupienia",
  blitz: "Sprint Blitz",
  mode: "Tryb rozmowy (/decide i inne)",
  brief: "Raport dnia (/brief)",
  streak: "Premia za serię dni",
};

const HOW_TO =
  "Ukończona sesja skupienia +25, rutyna i sprint Blitz +20, zadanie +15, /brief i /decide +10, a za serię dni premia do +35. Każde źródło ma przerwę i dzienny limit.";

/** Balance, how to earn and the last changes; everything comes from SQLite. */
export function XPBar({ xp, names }: { xp: XPStats; names: (extensionId: string) => string }) {
  const available = xp.xp_available ?? xp.xp;
  const history = xp.history ?? [];
  return (
    <section data-testid="xp-bar" aria-label="Saldo XP" className="aether-ultra space-y-2.5 rounded-xl px-4 py-3 text-xs">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <p>
          <strong data-testid="xp-available" className="text-lg font-semibold tabular-nums text-fg">
            {available} XP
          </strong>{" "}
          <span className="text-muted">do wydania</span>
        </p>
        <p className="flex flex-wrap gap-x-4 text-muted tabular-nums">
          <span>Zdobyte: {xp.xp_total ?? xp.xp}</span>
          <span>Wydane: {xp.xp_spent ?? 0}</span>
          <span>
            Dziś: {xp.today_points ?? 0} / {xp.daily_limit ?? 0}
          </span>
        </p>
      </div>
      <details>
        <summary className="cursor-pointer text-muted hover:text-fg">Jak zdobywać XP i historia</summary>
        <p className="mt-2 leading-relaxed text-muted">{HOW_TO}</p>
        {history.length > 0 && (
          <ul data-testid="xp-history" className="mt-2 max-h-36 space-y-1 overflow-y-auto pr-1">
            {history.slice(0, 12).map((entry, index) => (
              <li key={`${entry.at}-${index}`} className="flex justify-between gap-3">
                <span className="min-w-0 truncate">
                  {entry.kind === "spent" ? names(entry.source) : (SOURCES[entry.source] ?? entry.source)}
                </span>
                <span className={`shrink-0 tabular-nums ${entry.points > 0 ? "text-ok-text" : "text-muted"}`}>
                  {entry.points > 0 ? `+${entry.points}` : `−${-entry.points}`}
                </span>
              </li>
            ))}
          </ul>
        )}
      </details>
    </section>
  );
}

interface UnlockProps {
  item: ExtensionCatalogItem;
  available: number;
  busy: boolean;
  onUnlock: () => void;
}

/** Progress towards the price and the only way to unlock an Ultra extension. */
export function UltraUnlock({ item, available, busy, onUnlock }: UnlockProps) {
  const cost = item.xp_cost ?? 0;
  const missing = Math.max(0, cost - available);
  return (
    <div className="w-full space-y-2">
      <div
        role="progressbar"
        aria-label="Postęp do odblokowania"
        aria-valuemin={0}
        aria-valuemax={cost}
        aria-valuenow={Math.min(available, cost)}
        className="h-1.5 overflow-hidden rounded-full bg-tint/10"
      >
        <div className="aether-ultra-fill h-full" style={{ transform: `scaleX(${Math.min(1, available / cost)})` }} />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[11px] text-muted tabular-nums">
          {missing > 0 ? `Brakuje ${missing} XP` : "Masz dość XP"}
        </span>
        <button
          type="button"
          data-testid={`store-unlock-btn-${item.id}`}
          disabled={busy || missing > 0}
          onClick={onUnlock}
          className="aether-ultra-button rounded-lg px-3.5 py-2 text-xs font-medium disabled:opacity-45"
        >
          Odblokuj za {cost} XP
        </button>
      </div>
    </div>
  );
}
