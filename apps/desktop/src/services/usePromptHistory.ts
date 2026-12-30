import { useRef, useState, type KeyboardEvent } from "react";

/** ↑/↓ through earlier commands, newest first. What was being typed comes back after the newest one. */
export function usePromptHistory(setValue: (text: string) => void, history: string[]) {
  const [index, setIndex] = useState(-1);
  const typedRef = useRef("");

  /** Returns true when the key was used. */
  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>): boolean => {
    if ((e.key !== "ArrowUp" && e.key !== "ArrowDown") || e.shiftKey || e.ctrlKey || e.altKey || e.metaKey) {
      return false;
    }
    const { selectionStart, selectionEnd, value } = e.currentTarget;
    const atEdge = selectionStart === selectionEnd && (selectionStart === 0 || selectionStart === value.length);
    const next = index + (e.key === "ArrowUp" ? 1 : -1);
    if (!atEdge || next < -1 || next >= history.length) {
      return false;
    }
    e.preventDefault();
    if (index === -1) {
      typedRef.current = value;
    }
    setIndex(next);
    setValue(next === -1 ? typedRef.current : history[next]);
    return true;
  };

  return { browsing: index !== -1, onKeyDown, reset: () => setIndex(-1) };
}
