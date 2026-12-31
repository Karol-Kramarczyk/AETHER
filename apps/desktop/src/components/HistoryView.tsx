import { useState, type ReactNode } from "react";

export type HistorySection = "conversations" | "files" | "activity";

const SECTIONS: Array<{ id: HistorySection; label: string }> = [
  { id: "conversations", label: "Rozmowy" },
  { id: "files", label: "Pliki" },
  { id: "activity", label: "Dziennik zadań" },
];

/** Everything from the past in one place: conversations, folders for questions and the task log. */
export function HistoryView({ initial = "conversations", ...content }: Record<HistorySection, ReactNode> & { initial?: HistorySection }) {
  const available = SECTIONS.filter((section) => content[section.id]);
  const [chosen, setChosen] = useState<HistorySection>(initial);
  const active = content[chosen] ? chosen : available[0]?.id;
  return (
    <div className="aether-panel-enter min-h-0 w-full flex-1 overflow-y-auto px-5 py-6">
      <div className="mx-auto w-full max-w-3xl space-y-5">
        <div role="group" aria-label="Dział historii" className="flex flex-wrap gap-1.5">
          {available.map((section) => (
            <button
              key={section.id}
              type="button"
              aria-pressed={section.id === active}
              onClick={() => setChosen(section.id)}
              className={`rounded-full border px-3.5 py-1.5 text-xs ${
                section.id === active ? "border-edge-strong bg-tint/10 text-fg" : "border-edge text-muted lit-tint/5 hover:text-fg"
              }`}
            >
              {section.label}
            </button>
          ))}
        </div>
        {active && content[active]}
      </div>
    </div>
  );
}
