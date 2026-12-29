import { useEffect, useState } from "react";
import type { PluginArgSchema, PluginToolSummary } from "../../types/system";
import { FIELD, PRIMARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { ResultView, type RowAction } from "./ResultView";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

type Values = Record<string, string | boolean>;

const MULTILINE = new Set(["text", "content", "markdown"]);

function initialValues(tool: PluginToolSummary): Values {
  return Object.fromEntries(
    Object.entries(tool.args_schema?.properties ?? {}).map(([name, schema]) => [
      name,
      schema.type === "boolean" ? Boolean(schema.default) : String(schema.default ?? schema.enum?.[0] ?? ""),
    ])
  );
}

/** Leaves out empty optional values so that the plugin uses its own defaults. */
function toArgs(tool: PluginToolSummary, values: Values): Record<string, unknown> {
  const args: Record<string, unknown> = {};
  for (const [name, schema] of Object.entries(tool.args_schema?.properties ?? {})) {
    const value = values[name];
    if (typeof value === "boolean") {
      args[name] = value;
    } else if (value.trim() !== "" || tool.args_schema?.required?.includes(name)) {
      args[name] = schema.type === "integer" || schema.type === "number" ? Number(value) : value;
    }
  }
  return args;
}

function ArgField({
  name,
  schema,
  required,
  value,
  onChange,
}: {
  name: string;
  schema: PluginArgSchema;
  required: boolean;
  value: string | boolean;
  onChange: (value: string | boolean) => void;
}) {
  const label = schema.description ?? name;
  if (schema.type === "boolean") {
    return (
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={Boolean(value)}
          onChange={(e) => onChange(e.target.checked)}
          className="h-4 w-4 accent-[#7B3FE4]"
        />
        {label}
      </label>
    );
  }
  const common = {
    value: String(value),
    required,
    onChange: (e: { target: { value: string } }) => onChange(e.target.value),
    className: `${FIELD} w-full`,
  };
  return (
    <label className="block space-y-1">
      <span className="text-[#F2F2F5]/65">{label}</span>
      {schema.enum ? (
        <select {...common}>
          {schema.enum.map((option) => (
            <option key={option}>{option}</option>
          ))}
        </select>
      ) : MULTILINE.has(name) ? (
        <textarea {...common} rows={5} spellCheck={false} className={`${common.className} font-mono`} />
      ) : (
        <input
          {...common}
          type={schema.type === "integer" || schema.type === "number" ? "number" : "text"}
          step={schema.type === "number" ? "any" : undefined}
          min={schema.minimum}
          max={schema.maximum}
        />
      )}
    </label>
  );
}

interface GenericPanelProps extends PluginPanelProps {
  initialTool?: string;
}

/** Form and result for any plugin, built from its manifest. */
export function GenericPanel({ initialTool, ...props }: GenericPanelProps) {
  const { plugin } = props;
  const { run, busy, error } = usePluginTool(props);
  // Tools used from a result row are not offered as a bare form.
  const tools = plugin.tools.filter((tool) => !(plugin.id === "dev-ports" && tool.name === "kill_process"));
  const [toolName, setToolName] = useState(
    tools.find((tool) => tool.name === initialTool)?.name ?? tools[0]?.name ?? ""
  );
  const tool = tools.find((item) => item.name === toolName);
  const [values, setValues] = useState<Values>(() => (tool ? initialValues(tool) : {}));
  const [result, setResult] = useState<Record<string, unknown> | null>(null);

  const execute = async () => {
    if (!tool) {
      return;
    }
    setResult(null);
    setResult(await run(tool.name, toArgs(tool, values)));
  };

  // Reading local data needs no click; anything that uses the network or changes data waits for one,
  // unless the user named the action.
  const startsAtOnce =
    tool !== undefined &&
    !tool.args_schema?.required?.length &&
    (tool.risk_level === "R0" || (tool.risk_level === "R1" && tool.name === initialTool));
  useEffect(() => {
    if (startsAtOnce) {
      void execute();
    }
    // Only when another tool is chosen, not on every keystroke in the form.
  }, [toolName]);

  if (!tool) {
    return <Notice>Ta wtyczka nie ma żadnych akcji.</Notice>;
  }

  const rowAction: RowAction | undefined =
    plugin.id === "dev-ports"
      ? (section, row) =>
          section === "ports" && !row.protected ? (
            <button
              type="button"
              disabled={busy}
              onClick={() => void run("kill_process", { port: row.port, pid: row.pid })}
              className="rounded-md bg-[#E05A6D]/15 px-2 py-1 whitespace-nowrap text-[#F4A6B0] hover:bg-[#E05A6D]/25 disabled:opacity-45"
            >
              Zakończ (R2)
            </button>
          ) : null
      : undefined;
  const fields = Object.entries(tool.args_schema?.properties ?? {});

  return (
    <div className="space-y-4">
      {tools.length > 1 && (
        <div role="tablist" aria-label="Akcje wtyczki" className="flex flex-wrap gap-1">
          {tools.map((item) => (
            <button
              key={item.name}
              type="button"
              role="tab"
              aria-selected={item.name === toolName}
              onClick={() => {
                setToolName(item.name);
                setValues(initialValues(item));
                setResult(null);
              }}
              className={`rounded-lg px-2.5 py-1.5 ${
                item.name === toolName ? "bg-white/10 text-white" : "text-[#F2F2F5]/60 hover:bg-white/5"
              }`}
            >
              {item.title ?? item.name}
            </button>
          ))}
        </div>
      )}
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          void execute();
        }}
      >
        {fields.map(([name, schema]) => (
          <ArgField
            key={`${tool.name}-${name}`}
            name={name}
            schema={schema}
            required={tool.args_schema?.required?.includes(name) ?? false}
            value={values[name] ?? ""}
            onChange={(value) => setValues((prev) => ({ ...prev, [name]: value }))}
          />
        ))}
        <button type="submit" autoFocus={fields.length === 0} disabled={busy} className={PRIMARY_BUTTON}>
          {busy ? "Pracuję…" : result ? "Odśwież" : "Uruchom"}
          {tool.risk_level === "R2" && " (zgoda R2)"}
        </button>
      </form>
      {error && <Notice>{error}</Notice>}
      {result && <ResultView result={result} rowAction={rowAction} />}
    </div>
  );
}
