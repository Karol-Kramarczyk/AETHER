import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { PluginConfig, PluginConfigField } from "../../types/system";
import { FIELD, PRIMARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";

/** Text of every field; converted back to typed values only when saving. */
type Draft = Record<string, string | boolean>;

function toDraft(config: PluginConfig): Draft {
  return Object.fromEntries(
    config.fields.map((field) => {
      const value = config.values[field.name];
      if (field.type === "boolean") {
        return [field.name, Boolean(value)];
      }
      return [field.name, Array.isArray(value) ? value.join("\n") : String(value ?? "")];
    })
  );
}

function toValue(field: PluginConfigField, value: string | boolean): unknown {
  if (typeof value === "boolean") {
    return value;
  }
  if (field.type === "array") {
    return value.split("\n").map((line) => line.trim()).filter(Boolean);
  }
  return field.type === "integer" ? Number(value) : value.trim();
}

export function PluginConfigForm({
  pluginId,
  transport,
  onSaved,
}: {
  pluginId: string;
  transport: AetherTransport;
  onSaved?: (values: Record<string, unknown>) => void;
}) {
  const [fields, setFields] = useState<PluginConfigField[]>([]);
  const [draft, setDraft] = useState<Draft>({});
  const [state, setState] = useState<"loading" | "ready" | "saving" | "saved">("loading");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    transport.getPluginConfig!(pluginId).then(
      (config) => {
        if (!cancelled) {
          setFields(config.fields);
          setDraft(toDraft(config));
          setState("ready");
        }
      },
      (err: unknown) => !cancelled && setError(errorText(err, "Nie udało się odczytać ustawień wtyczki."))
    );
    return () => {
      cancelled = true;
    };
  }, [pluginId, transport]);

  const change = (name: string, value: string | boolean) => {
    setDraft((prev) => ({ ...prev, [name]: value }));
    setState("ready");
  };

  const save = async () => {
    setState("saving");
    setError(null);
    try {
      const config = await transport.savePluginConfig!(
        pluginId,
        Object.fromEntries(fields.map((field) => [field.name, toValue(field, draft[field.name])]))
      );
      setDraft(toDraft(config));
      setState("saved");
      onSaved?.(config.values);
    } catch (err) {
      setError(errorText(err, "Nie udało się zapisać ustawień wtyczki."));
      setState("ready");
    }
  };

  return (
    <form
      data-testid={`plugin-config-${pluginId}`}
      className="space-y-3 rounded-lg bg-white/4 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      {fields.map((field) => {
        const id = `${pluginId}-${field.name}`;
        const value = draft[field.name];
        return (
          <div
            key={field.name}
            className={field.type === "array" ? "space-y-1.5" : "flex items-center justify-between gap-3"}
          >
            <label htmlFor={id} className="font-medium">
              {field.title}
            </label>
            {field.type === "boolean" ? (
              <input
                id={id}
                type="checkbox"
                checked={Boolean(value)}
                onChange={(e) => change(field.name, e.target.checked)}
                className="h-4 w-4 accent-[#7B3FE4]"
              />
            ) : field.type === "array" ? (
              <textarea
                id={id}
                rows={4}
                value={String(value)}
                onChange={(e) => change(field.name, e.target.value)}
                className={`${FIELD} w-full font-mono`}
              />
            ) : field.options ? (
              <select
                id={id}
                value={String(value)}
                onChange={(e) => change(field.name, e.target.value)}
                className={FIELD}
              >
                {field.options.map((option) => (
                  <option key={option}>{option}</option>
                ))}
              </select>
            ) : (
              <input
                id={id}
                type={field.type === "integer" ? "number" : "text"}
                required={field.type === "integer"}
                min={field.minimum ?? undefined}
                max={field.maximum ?? undefined}
                value={String(value)}
                onChange={(e) => change(field.name, e.target.value)}
                className={`${FIELD} ${field.type === "integer" ? "w-24" : "w-56"}`}
              />
            )}
          </div>
        );
      })}
      {error && <Notice>{error}</Notice>}
      {fields.length > 0 && (
        <button type="submit" disabled={state === "saving"} className={PRIMARY_BUTTON}>
          {state === "saved" ? "Zapisano" : "Zapisz ustawienia"}
        </button>
      )}
    </form>
  );
}
