import { useEffect, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import type { LocalAnswer } from "../types/system";

const PROMPTS: Array<{ label: string; prompt: string }> = [
  { label: "Skróć", prompt: "Skróć swoją ostatnią odpowiedź do najważniejszych informacji." },
  { label: "Wyjaśnij prościej", prompt: "Wyjaśnij swoją ostatnią odpowiedź prostszymi słowami, na przykładzie." },
  { label: "Przykład kodu", prompt: "Pokaż krótki, działający przykład kodu do swojej ostatniej odpowiedzi." },
];
const CHIP =
  "rounded-full border border-white/12 bg-white/5 px-2.5 py-1 text-[11px] text-[#F2F2F5]/80 transition hover:border-white/30 hover:text-white disabled:opacity-40";

/** Quick follow-ups under the latest reply. Each one runs only after a click. */
export function SmartChips({
  reply,
  question,
  transport,
  busy,
  onAsk,
  onSpeak,
}: {
  reply: string;
  /** What the user asked before this reply; needed for the comparison with a local model. */
  question: string | null;
  transport: AetherTransport;
  busy: boolean;
  onAsk: (prompt: string) => void;
  onSpeak?: (text: string) => void;
}) {
  const [localModel, setLocalModel] = useState<string | null>(null);
  const [comparing, setComparing] = useState(false);
  const [local, setLocal] = useState<LocalAnswer | null>(null);
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);

  useEffect(() => {
    let cancelled = false;
    transport.getLocalModels?.().then(
      (models) => !cancelled && setLocalModel(models[0] ?? null),
      () => undefined // no Ollama, so no button
    );
    return () => {
      cancelled = true;
    };
  }, [transport]);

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
      <div className="flex flex-wrap gap-1.5">
        {PROMPTS.map((item) => (
          <button key={item.label} type="button" disabled={busy} onClick={() => onAsk(item.prompt)} className={CHIP}>
            {item.label}
          </button>
        ))}
        {onSpeak && (
          <button type="button" onClick={() => onSpeak(reply)} className={CHIP}>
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
        <p role={message.error ? "alert" : "status"} className={message.error ? "text-[#F4A6B0]" : "text-[#7FDAB3]"}>
          {message.text}
        </p>
      )}
      {local && (
        <div data-testid="local-comparison" className="grid gap-2 sm:grid-cols-2">
          {[
            { title: "Gemini", text: reply },
            { title: `${local.model} · lokalnie · ${String(local.seconds).replace(".", ",")} s`, text: local.answer },
          ].map((side) => (
            <section key={side.title} aria-label={side.title} className="rounded-lg bg-white/5 p-2.5">
              <p className="mb-1 text-[11px] text-[#F2F2F5]/55">{side.title}</p>
              <p className="max-h-52 overflow-y-auto leading-relaxed whitespace-pre-wrap select-text">{side.text}</p>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
