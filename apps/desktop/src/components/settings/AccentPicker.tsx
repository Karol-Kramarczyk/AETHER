import type { AccentId } from "../../types/system";

export const ACCENTS: Array<{ id: AccentId; label: string; color: string }> = [
  { id: "violet", label: "Deep Violet", color: "#7B3FE4" },
  { id: "ice", label: "Ice Blue", color: "#5B9BD5" },
  { id: "emerald", label: "Emerald", color: "#45B084" },
  { id: "graphite", label: "Graphite", color: "#8A8F9C" },
];

export function AccentPicker({
  value,
  disabled,
  onChange,
}: {
  value: AccentId;
  disabled: boolean;
  onChange: (accent: AccentId) => void;
}) {
  return (
    <div role="radiogroup" aria-label="Kolor akcentu" className="flex flex-wrap gap-2">
      {ACCENTS.map((accent) => (
        <button
          key={accent.id}
          type="button"
          role="radio"
          aria-checked={accent.id === value}
          disabled={disabled}
          onClick={() => onChange(accent.id)}
          className={`flex items-center gap-2 rounded-lg border px-3 py-2 disabled:opacity-45 ${
            accent.id === value ? "border-white/45 bg-white/8" : "border-white/10 hover:border-white/25"
          }`}
        >
          <span aria-hidden="true" className="h-3.5 w-3.5 rounded-full" style={{ background: accent.color }} />
          {accent.label}
        </button>
      ))}
    </div>
  );
}
