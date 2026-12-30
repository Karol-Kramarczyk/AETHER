import { useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from "./settings/ui";

export function stripFormatting(raw: string): string {
  return raw
    .replace(/<[^>]+>/g, " ")
    .replace(/```[\s\S]*?```/g, (block) => block.replace(/```[a-zA-Z0-9_-]*\n?|```/g, ""))
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/^>\s?/gm, "")
    .replace(/(\*\*|__|\*|_|~~|`)/g, "")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/[ \t]+/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export interface ScratchpadPanelProps {
  transport?: AetherTransport;
  initialAppend?: string | null;
  onSendToChat: (text: string) => void;
  onClose: () => void;
}

/** Compact slide-out Scratchpad persisted in SQLite via backend (zero localStorage). */
export function ScratchpadPanel({
  transport,
  initialAppend,
  onSendToChat,
  onClose,
}: ScratchpadPanelProps) {
  const [content, setContent] = useState("");
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  // Until the saved note is known, nothing may be written over it.
  const [ready, setReady] = useState(false);
  const unsaved = useRef<string | null>(null);

  useEscapeLayer(true, ESC.menu, onClose);

  // Closing in any way (Esc, header, chat) keeps what was typed.
  useEffect(
    () => () => {
      if (unsaved.current !== null) {
        void transport?.saveScratchpad?.(unsaved.current).catch(() => undefined);
      }
    },
    [transport]
  );

  useEffect(() => {
    let active = true;
    void (async () => {
      let loaded = "";
      if (transport?.getScratchpad) {
        try {
          loaded = (await transport.getScratchpad()).content;
        } catch {
          if (active) {
            setContent(initialAppend?.trim() ?? "");
            setStatus("Nie udało się wczytać karteczki. Zamknij ją i otwórz ponownie.");
          }
          return;
        }
      }
      if (!active) return;
      setReady(true);
      const merged = initialAppend?.trim()
        ? loaded
          ? `${loaded}\n${initialAppend.trim()}`
          : initialAppend.trim()
        : loaded;
      setContent(merged);
      if (initialAppend?.trim() && transport?.saveScratchpad) {
        void transport.saveScratchpad(merged).catch(() => {
          unsaved.current = merged;
          setStatus("Nie zapisano. Spróbuj ponownie.");
        });
      }
    })();
    return () => {
      active = false;
    };
  }, [initialAppend, transport]);

  const persist = async (next: string) => {
    setContent(next);
    if (!ready || !transport?.saveScratchpad) return;
    unsaved.current = next;
    setSaving(true);
    try {
      await transport.saveScratchpad(next);
      if (unsaved.current === next) {
        unsaved.current = null;
      }
      setStatus("Zapisano w SQLite");
    } catch {
      setStatus("Nie zapisano. Spróbuj ponownie.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <aside
      aria-label="Szybka karteczka"
      data-testid="scratchpad-panel"
      className="aether-float aether-tile-enter w-full space-y-2.5 rounded-2xl p-3.5 text-xs text-fg"
    >
      <header className="flex items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">Szybka karteczka (/karteczka)</h3>
          <p className="text-[11px] text-muted">
            {saving ? "Zapisuję…" : status ?? "Przechowywana lokalnie w SQLite (zero localStorage)"}
          </p>
        </div>
        <button type="button" onClick={onClose} className={SECONDARY_BUTTON}>
          Zamknij
        </button>
      </header>

      <textarea
        data-testid="scratchpad-textarea"
        aria-label="Treść szybkiej karteczki"
        value={content}
        maxLength={20000}
        readOnly={!ready}
        onChange={(e) => {
          setContent(e.target.value);
          unsaved.current = e.target.value;
        }}
        onBlur={() => unsaved.current !== null && void persist(content)}
        placeholder="Zapisz szybki pomysł, fragment kodu lub listę…"
        className="min-h-32 w-full resize-y rounded-xl border border-edge bg-canvas p-3 text-xs text-fg placeholder:text-muted focus:border-accent/60 focus:outline-none"
      />

      <footer className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            data-testid="scratchpad-strip-btn"
            disabled={!ready || !content.trim()}
            onClick={() => void persist(stripFormatting(content))}
            className={SECONDARY_BUTTON}
          >
            Wyczyść formatowanie
          </button>
          <button
            type="button"
            data-testid="scratchpad-save-btn"
            disabled={!ready || saving}
            onClick={() => void persist(content)}
            className={SECONDARY_BUTTON}
          >
            Zapisz
          </button>
        </div>
        <button
          type="button"
          data-testid="scratchpad-send-chat-btn"
          disabled={!content.trim()}
          onClick={() => {
            void persist(content);
            onSendToChat(content.trim());
          }}
          className={PRIMARY_BUTTON}
        >
          Wrzuć do czatu
        </button>
      </footer>
    </aside>
  );
}
