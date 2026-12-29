import { useEffect, useMemo, useState, type KeyboardEvent } from "react";
import type { AetherTransport } from "./apiClient";
import { suggestSlash, type SlashContext, type SlashSuggestion } from "./slashCommands";

export const EMPTY_SLASH_CONTEXT: SlashContext = { scenes: [], plugins: [] };

export async function loadSlashContext(transport: AetherTransport): Promise<SlashContext> {
  const [scenes, workspaces, plugins] = await Promise.all([
    transport.getScenes?.().catch(() => []) ?? [],
    transport.getWorkspaces?.().catch(() => []) ?? [],
    transport.listPlugins?.().catch(() => null) ?? null,
  ]);
  return {
    scenes: [...scenes, ...workspaces].map((item) => item.name),
    plugins: (plugins?.plugins ?? []).filter((plugin) => plugin.enabled),
  };
}

/** Suggestions for "/" commands plus keyboard handling shared by the command field and the Orb. */
export function useSlashCompletion(
  value: string,
  setValue: (value: string) => void,
  submit: (value: string) => void,
  transport?: AetherTransport
) {
  const [context, setContext] = useState<SlashContext>(EMPTY_SLASH_CONTEXT);
  const [index, setIndex] = useState(0);
  const [closedFor, setClosedFor] = useState<string | null>(null);
  const active = value.startsWith("/");

  useEffect(() => {
    if (!active || !transport) {
      return;
    }
    let cancelled = false;
    void loadSlashContext(transport).then((next) => {
      if (!cancelled) {
        setContext(next);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [active, transport]);
  useEffect(() => setIndex(0), [value]);

  const suggestions = useMemo<SlashSuggestion[]>(
    () => (active && closedFor !== value ? suggestSlash(value, context).slice(0, 10) : []),
    [active, closedFor, context, value]
  );
  const selected = suggestions[Math.min(index, suggestions.length - 1)];

  const choose = (item: SlashSuggestion) => {
    if (item.complete) {
      submit(item.value);
    } else {
      setValue(`${item.value} `);
    }
  };

  /** Returns true when the key was used by the suggestion list. */
  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>): boolean => {
    if (!selected) {
      return false;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      const step = e.key === "ArrowDown" ? 1 : -1;
      setIndex((prev) => (prev + step + suggestions.length) % suggestions.length);
    } else if (e.key === "Tab" && !e.shiftKey) {
      setValue(`${selected.value} `);
    } else if (e.key === "Enter") {
      choose(selected);
    } else if (e.key === "Escape") {
      setClosedFor(value);
    } else {
      return false;
    }
    e.preventDefault();
    return true;
  };

  return { suggestions, selected, choose, onKeyDown };
}
