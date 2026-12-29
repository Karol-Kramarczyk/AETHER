import type { SlashSuggestion } from "../services/slashCommands";

export function SlashSuggestions({
  suggestions,
  selected,
  onChoose,
}: {
  suggestions: SlashSuggestion[];
  selected: SlashSuggestion | undefined;
  onChoose: (suggestion: SlashSuggestion) => void;
}) {
  if (suggestions.length === 0) {
    return null;
  }
  return (
    <ul
      role="listbox"
      aria-label="Komendy"
      data-testid="slash-suggestions"
      className="aether-settings max-h-52 overflow-y-auto rounded-lg border border-white/10 bg-[#0C0D12] p-1 text-xs text-[#F2F2F5]"
    >
      {suggestions.map((item) => (
        <li
          key={item.value}
          role="option"
          aria-selected={item === selected}
          // Keeps the caret in the command field.
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => onChoose(item)}
          className={`flex cursor-pointer items-baseline justify-between gap-3 rounded-md px-2.5 py-1.5 ${
            item === selected ? "bg-[#7B3FE4]/30" : "hover:bg-white/6"
          }`}
        >
          <span className="shrink-0 font-mono">{item.value}</span>
          <span className="truncate text-[#F2F2F5]/55">{item.hint}</span>
        </li>
      ))}
    </ul>
  );
}
