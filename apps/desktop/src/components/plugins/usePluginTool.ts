import { useCallback, useRef, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { PluginRecord, TaskRecord } from "../../types/system";

export interface PluginPanelProps {
  plugin: PluginRecord;
  transport: AetherTransport;
  /** A tool needs consent or its result comes as a task; the caller shows the task tile. */
  onTask: (task: TaskRecord) => void;
  onClose?: () => void;
}

/** Runs tools of one plugin. A call that turned into a task resolves to `null`. */
export function usePluginTool({ plugin, transport, onTask }: PluginPanelProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Panels load data in effects that depend on `run`, so it must not change with the callback.
  const onTaskRef = useRef(onTask);
  onTaskRef.current = onTask;

  const run = useCallback(
    async <T,>(tool: string, args: Record<string, unknown> = {}): Promise<T | null> => {
      setBusy(true);
      setError(null);
      try {
        const response = await transport.runPluginTool!(plugin.id, tool, args);
        if ("task" in response) {
          onTaskRef.current(response.task);
          return null;
        }
        return response.result as T;
      } catch (err) {
        setError(errorText(err, "Wtyczka nie odpowiedziała."));
        return null;
      } finally {
        setBusy(false);
      }
    },
    [plugin.id, transport]
  );

  return { run, busy, error };
}
