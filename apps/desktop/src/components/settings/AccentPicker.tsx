import type { AccentId, ThemeId } from "../../types/system";

export const ACCENTS: Array<{ id: AccentId; label: string; color: string }> = [
  { id: "theme", label: "Kolor motywu", color: "" },
  { id: "violet", label: "Deep Violet", color: "#8B5CF0" },
  { id: "ice", label: "Ice Blue", color: "#5B9BD5" },
  { id: "emerald", label: "Emerald", color: "#45B084" },
  { id: "graphite", label: "Graphite", color: "#8A8F9C" },
];

const THEMES: Array<{ id: ThemeId; label: string; description: string }> = [
  { id: "obsidian-glass", label: "Obsidian Glass", description: "Przydymione szkło, lekkie rozmycie tylko na małych pływających elementach." },
  { id: "obsidian-matte", label: "Obsidian Matte", description: "Te same kolory bez rozmycia. Najlżejszy dla karty graficznej." },
];

export function ThemePicker({
  value,
  disabled,
  onChange,
}: {
  value: ThemeId;
  disabled: boolean;
  onChange: (theme: ThemeId) => void;
}) {
  return (
    <div role="radiogroup" aria-label="Motyw" className="grid gap-2 @lg:grid-cols-2">
      {THEMES.map((theme) => (
        <button
          key={theme.id}
          type="button"
          role="radio"
          aria-label={theme.label}
          aria-checked={theme.id === value}
          disabled={disabled}
          onClick={() => onChange(theme.id)}
          className={`flex flex-col rounded-lg border p-3 text-left disabled:opacity-45 ${
            theme.id === value ? "border-accent bg-accent/10" : "border-edge hover:border-edge-strong"
          }`}
        >
          {/* The preview reads the tokens of its own theme. */}
          <span data-theme={theme.id} aria-hidden="true" className="aether-backdrop mb-2.5 flex h-14 w-full items-center justify-center gap-2 rounded-lg p-2">
            <span className="aether-float h-7 w-2/3 rounded-full" style={{ backdropFilter: "none" }} />
            <span className="h-7 w-7 rounded-full" style={{ background: "var(--accent)" }} />
          </span>
          <span className="font-medium">{theme.label}</span>
          <span className="mt-0.5 block leading-relaxed text-muted">{theme.description}</span>
        </button>
      ))}
    </div>
  );
}

export function AccentPicker({
  theme,
  value,
  disabled,
  onChange,
}: {
  theme: ThemeId;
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
            accent.id === value ? "border-edge-strong bg-tint/8" : "border-edge hover:border-edge-strong"
          }`}
        >
          <span
            data-theme={theme}
            aria-hidden="true"
            className="h-3.5 w-3.5 rounded-full"
            style={{ background: accent.color || "var(--accent)" }}
          />
          {accent.label}
        </button>
      ))}
    </div>
  );
}
