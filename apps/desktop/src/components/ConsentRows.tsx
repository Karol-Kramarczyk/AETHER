import type { ApprovalRequestRecord } from "../types/system";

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
            {value}
            {note && <span className="mt-0.5 block text-[11px] text-muted">{note}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}
