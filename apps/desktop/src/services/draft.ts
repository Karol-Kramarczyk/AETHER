import { useState, useSyncExternalStore } from "react";

/** Text of a command field, kept outside the field so that changing the view does not lose it. Memory only. */
export interface Draft {
  get: () => string;
  set: (text: string) => void;
  subscribe: (listener: () => void) => () => void;
}

export function createDraft(): Draft {
  let text = "";
  const listeners = new Set<() => void>();
  return {
    get: () => text,
    set: (next) => {
      text = next;
      listeners.forEach((listener) => listener());
    },
    subscribe: (listener) => {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
  };
}

/** Without a draft from the parent the field keeps its own. */
export function useDraft(shared?: Draft): [string, (text: string) => void] {
  const [own] = useState(createDraft);
  const draft = shared ?? own;
  return [useSyncExternalStore(draft.subscribe, draft.get), draft.set];
}
