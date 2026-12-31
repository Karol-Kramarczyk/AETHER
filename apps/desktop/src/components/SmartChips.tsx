import { useEffect, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import type { LocalAnswer } from "../types/system";

const PROMPTS: Array<{ label: string; prompt: (which: string) => string }> = [
  { label: "Skróć", prompt: (which) => `Skróć ${which} do najważniejszych informacji.` },
  { label: "Wyjaśnij prościej", prompt: (which) => `Wyjaśnij ${which} prostszymi słowami, na przykładzie.` },
  { label: "Przykład kodu", prompt: (which) => `Pokaż krótki, działający przykład kodu. Dotyczy: ${which}.` },
];
const QUOTE_CHARS = 160;
const CHIP =
  "rounded-full border border-edge bg-tint/5 px-2.5 py-1 text-[11px] text-fg/80 transition lit-tint/4 lit-ring-edge-strong hover:text-fg disabled:opacity-40";

/** Quick follow-ups under a reply. Each one runs only after a click. */
export function SmartChips({
  reply,
  question,
  transport,
  busy,
  onAsk,
  onSpeak,
  latest = true,
}: {
  reply: string;
  /** What the user asked before this reply; needed for the comparison with a local model. */
  question: string | null;
  transport: AetherTransport;
  busy: boolean;
  onAsk: (prompt: string) => void;
  onSpeak?: (text: string) => void;
  /** An older reply keeps its row hidden until the pointer or the focus gets there. */
  latest?: boolean;
}) {
  const quote = reply.replace(/\s+/g, " ").slice(0, QUOTE_CHARS);
  const which = latest ? "swoją ostatnią odpowiedź" : `swoją wcześniejszą odpowiedź, która zaczyna się od „${quote}”`;
  const [localModel, setLocalModel] = useState<string | null>(null);
  const [comparing, setComparing] = useState(false);
  const [local, setLocal] = useState<LocalAnswer | null>(null);
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);

  useEffect(() => {
    if (!latest) {
      return;
    }
    let cancelled = false;
    transport.getLocalModels?.().then(
      (models) => !cancelled && setLocalModel(models[0] ?? null),
      () => undefined // no Ollama, so no button
    );
    return () => {
      cancelled = true;
    };
  }, [latest, transport]);

  const save = async () => {
    try {
      const saved = await transport.runPluginTool!("notes-quickpad", "save", { content: reply, tags: "ai" });
      setMessage({ text: "result" in saved ? String(saved.result.summary) : "Zapisano notatkę.", error: false });
    } catch (err) {
      setMessage({ text: errorText(err, "Nie udało się zapisać notatki."), error: true });
    }
  };
  const compare = async () => {
    setComparing(true);
    setMessage(null);
    try {
      setLocal(await transport.compareWithLocal!(question!));
    } catch (err) {
      setMessage({ text: errorText(err, "Lokalny model nie odpowiedział."), error: true });
    } finally {
      setComparing(false);
    }
  };

  return (
    <div data-testid="smart-chips" className="space-y-2 text-xs">
      <div className={`flex flex-wrap gap-1.5 ${latest ? "" : "opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100"}`}>
        {PROMPTS.map((item) => (
          <button key={item.label} type="button" disabled={busy} onClick={() => onAsk(item.prompt(which))} className={CHIP}>
            {item.label}
          </button>
        ))}
        {onSpeak && (
          <button type="button" data-testid="speak-message-btn" onClick={() => onSpeak(reply)} className={CHIP}>
            Czytaj
          </button>
        )}
        {transport.runPluginTool && (
          <button type="button" onClick={() => void save()} className={CHIP}>
            Zapisz do notatek
          </button>
        )}
        {localModel && question && transport.compareWithLocal && (
          <button type="button" disabled={comparing} onClick={() => void compare()} className={CHIP}>
            {comparing ? `${localModel} odpowiada…` : "Porównaj z lokalnym"}
          </button>
        )}
      </div>
      {message && (
        <p role={message.error ? "alert" : "status"} className={message.error ? "text-danger-text" : "text-ok-text"}>
          {message.text}
        </p>
      )}
      {local && (
        <div data-testid="local-comparison" className="grid gap-2 sm:grid-cols-2">
          {[
            { title: "Gemini", text: reply },
            { title: `${local.model} · lokalnie · ${String(local.seconds).replace(".", ",")} s`, text: local.answer },
          ].map((side) => (
            <section key={side.title} aria-label={side.title} className="rounded-lg bg-tint/5 p-2.5">
              <p className="mb-1 text-[11px] text-muted">{side.title}</p>
              <p className="max-h-52 overflow-y-auto leading-relaxed whitespace-pre-wrap select-text">{side.text}</p>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
