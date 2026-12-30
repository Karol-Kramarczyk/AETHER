import type { ApprovalRequestRecord } from "../types/system";

/** From this many targets on they are a list to scroll: every planned move or file can be read before consent. */
const LONG_LIST = 4;

/** What is going to happen, to what, and whether it can be taken back: the same three rows everywhere. */
export function ConsentRows({ approval }: { approval: ApprovalRequestRecord }) {
  const effect = approval.expected_effect === approval.operation_summary ? "" : approval.expected_effect;
  const rows = [
    ["Akcja", approval.operation_summary, [effect, `Narzędzie: ${approval.tool_name}`].filter(Boolean).join(" · ")],
    [
      "Zakres",
      approval.target_resources.join(", ") || "Tylko to polecenie",
      approval.sends_data_externally ? "Wysyła dane poza komputer" : "Wyłącznie lokalnie",
    ],
    ["Cofnięcie", approval.reversible ? "Odwracalne" : "Nieodwracalne", null],
  ] as const;
  return (
    <dl data-testid="consent-rows" className="divide-y divide-edge">
      {rows.map(([term, value, note]) => (
        <div key={term} className="flex gap-3 py-2 first:pt-0 last:pb-0">
          <dt className="w-16 shrink-0 text-muted">{term}</dt>
          <dd className="min-w-0 flex-1 break-words">
            {term === "Zakres" && approval.target_resources.length >= LONG_LIST ? (
              <ul
                data-testid="consent-targets"
                tabIndex={0}
                aria-label="Pełny zakres operacji"
                className="max-h-48 select-text space-y-0.5 overflow-y-auto rounded-lg bg-tint/4 p-2 font-mono text-[11px]"
              >
                {approval.target_resources.map((target, index) => (
                  <li key={index}>{target}</li>
                ))}
              </ul>
            ) : (
              value
            )}
            {note && <span className="mt-0.5 block text-[11px] text-muted">{note}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}
