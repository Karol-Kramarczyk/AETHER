import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { ContextRule, ResponseStyle } from "../../types/system";
import { Card, FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "./ui";

const EMPTY: ContextRule = { process: "", title: "", fullscreen: false, dnd: true, response_style: null };
const PRESETS: Array<{ label: string; rule: ContextRule }> = [
  { label: "Gra lub film na pełnym ekranie", rule: { ...EMPTY, fullscreen: true } },
  { label: "VS Code: krótkie odpowiedzi", rule: { ...EMPTY, process: "Code.exe", dnd: false, response_style: "short" } },
];
const STYLES: Array<{ id: ResponseStyle; label: string }> = [
  { id: "short", label: "krótkie odpowiedzi" },
  { id: "normal", label: "zwykłe odpowiedzi" },
  { id: "detailed", label: "szczegółowe odpowiedzi" },
];

/** What changes by itself while a given window is active. Only names are compared, locally (R0). */
export function ContextRulesCard({ transport }: { transport: AetherTransport }) {
  const [rules, setRules] = useState<ContextRule[] | null>(null);
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    transport.getContextRules!().then(
      (next) => !cancelled && setRules(next),
      (err: unknown) => !cancelled && setError(errorText(err, "Nie udało się odczytać reguł."))
    );
    return () => {
      cancelled = true;
    };
  }, [transport]);

  const edit = (next: ContextRule[]) => {
    setRules(next);
    setState("idle");
  };
  const set = (index: number, change: Partial<ContextRule>) =>
    edit(rules!.map((rule, i) => (i === index ? { ...rule, ...change } : rule)));
  const save = async () => {
    setState("saving");
    setError(null);
    try {
      setRules(await transport.saveContextRules!(rules!));
      setState("saved");
    } catch (err) {
      setError(errorText(err, "Nie udało się zapisać reguł."));
      setState("idle");
    }
  };

  return (
    <Card
      testId="context-rules-card"
      title="Reguły aktywnego okna"
      description="Gdy okno pasuje do reguły, AETHER sam włącza „Nie przeszkadzać” albo zmienia długość odpowiedzi. Po przejściu do innego okna wszystko wraca."
    >
      <ul className="space-y-2">
        {rules?.map((rule, index) => (
          <li key={index} data-testid="context-rule" className="flex flex-wrap items-center gap-2 rounded-lg bg-white/4 p-3">
            <input
              aria-label={`Reguła ${index + 1}: program`}
              placeholder="Program, np. Code.exe"
              value={rule.process}
              onChange={(e) => set(index, { process: e.target.value })}
              className={`${FIELD} w-44`}
            />
            <input
              aria-label={`Reguła ${index + 1}: fragment tytułu`}
              placeholder="Fragment tytułu"
              value={rule.title}
              onChange={(e) => set(index, { title: e.target.value })}
              className={`${FIELD} w-40`}
            />
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={rule.fullscreen}
                onChange={(e) => set(index, { fullscreen: e.target.checked })}
                className="h-4 w-4 accent-accent"
              />
              pełny ekran
            </label>
            <span aria-hidden="true">→</span>
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={rule.dnd}
                onChange={(e) => set(index, { dnd: e.target.checked })}
                className="h-4 w-4 accent-accent"
              />
              nie przeszkadzać
            </label>
            <select
              aria-label={`Reguła ${index + 1}: styl odpowiedzi`}
              value={rule.response_style ?? ""}
              onChange={(e) => set(index, { response_style: (e.target.value || null) as ResponseStyle | null })}
              className={FIELD}
            >
              <option value="">styl bez zmian</option>
              {STYLES.map((style) => (
                <option key={style.id} value={style.id}>
                  {style.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              aria-label={`Usuń regułę ${index + 1}`}
              onClick={() => edit(rules.filter((_, i) => i !== index))}
              className="ml-auto px-1.5 text-[#F2F2F5]/60 hover:text-white"
            >
              ×
            </button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        {PRESETS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            disabled={!rules}
            onClick={() => edit([...rules!, preset.rule])}
            className={SECONDARY_BUTTON}
          >
            + {preset.label}
          </button>
        ))}
        <button type="button" disabled={!rules} onClick={() => edit([...rules!, EMPTY])} className={SECONDARY_BUTTON}>
          + Własna
        </button>
        <button type="button" disabled={!rules || state === "saving"} onClick={() => void save()} className={`${PRIMARY_BUTTON} ml-auto`}>
          {state === "saved" ? "Zapisano" : "Zapisz reguły"}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-[#F4A6B0]">
          {error}
        </p>
      )}
    </Card>
  );
}
