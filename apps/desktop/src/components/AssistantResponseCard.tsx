import type { AIStatusResponse, ConversationMessage } from "../types/system";

interface AssistantResponseCardProps {
  messages: ConversationMessage[];
  streamingText: string;
  streaming: boolean;
  aiStatus: AIStatusResponse | null;
  onClear: () => void;
  onStopStream: () => void;
}

export function AssistantResponseCard({
  messages,
  streamingText,
  streaming,
  aiStatus,
  onClear,
  onStopStream,
}: AssistantResponseCardProps) {
  const recentMessages = messages.slice(-4);
  const showCard = recentMessages.length > 0 || streaming;

  if (!showCard) {
    return null;
  }

  return (
    <section
      aria-label="Odpowiedź lokalnego AI"
      data-testid="ai-conversation-card"
      className="aether-tile-enter w-full max-w-xl rounded-2xl border border-white/10 bg-[#191A20] p-5 shadow-xl"
    >
      <div className="flex items-center justify-between gap-3 border-b border-white/10 pb-3">
        <div>
          <p className="text-[11px] uppercase tracking-wider text-[#F2F2F5]/45">
            Lokalne AI ({aiStatus?.configured_model ?? "Ollama"})
          </p>
          <p className="text-xs text-[#F2F2F5]/75">
            {streaming ? "Generowanie odpowiedzi..." : "Kontekst rozmowy zapisany lokalnie"}
          </p>
        </div>

        {streaming ? (
          <button
            type="button"
            onClick={onStopStream}
            className="rounded-lg border border-[#E05A6D]/40 bg-[#E05A6D]/15 px-3 py-1.5 text-xs font-medium text-[#F4A6B0] transition hover:bg-[#E05A6D]/25"
          >
            Zatrzymaj
          </button>
        ) : (
          <button
            type="button"
            onClick={onClear}
            className="rounded-lg border border-white/10 bg-[#101114] px-3 py-1.5 text-xs font-medium text-[#F2F2F5]/80 transition hover:border-[#9275E8]/50"
          >
            Wyczyść kontekst
          </button>
        )}
      </div>

      {aiStatus?.routing_warning && (
        <p className="mt-3 rounded-lg border border-[#E5A93C]/30 bg-[#E5A93C]/10 px-3 py-2 text-xs text-[#F2C97D]">
          {aiStatus.routing_warning}
        </p>
      )}

      <div className="mt-3 space-y-2.5 text-xs">
        {recentMessages.map((msg) => (
          <div
            key={msg.id}
            className={`rounded-xl px-3.5 py-2.5 ${
              msg.role === "user"
                ? "bg-[#101114] text-[#F2F2F5]/85"
                : "border border-[#9275E8]/25 bg-[#9275E8]/10 text-[#F2F2F5]"
            }`}
          >
            <span className="mb-1 block text-[10px] uppercase tracking-wider text-[#F2F2F5]/45">
              {msg.role === "user" ? "Ty" : `AETHER (${msg.model ?? "local"})`}
            </span>
            <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>
          </div>
        ))}

        {streaming && (
          <div className="rounded-xl border border-[#9275E8]/35 bg-[#9275E8]/10 px-3.5 py-2.5 text-[#F2F2F5]">
            <span className="mb-1 block text-[10px] uppercase tracking-wider text-[#C5B4FA]">
              AETHER (strumień lokalny)
            </span>
            <p className="whitespace-pre-wrap leading-relaxed">
              {streamingText || "Oczekiwanie na pierwszy token..."}
            </p>
          </div>
        )}
      </div>
    </section>
  );
}
