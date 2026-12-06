import { useState } from "react";
import type { AIStatusResponse, ConversationMessage } from "../types/system";

interface AssistantResponseCardProps {
  messages: ConversationMessage[];
  streamingText: string;
  streaming: boolean;
  aiStatus: AIStatusResponse | null;
  activeModel?: string | null;
  streamWarning?: string | null;
  onClear: () => void;
  onStopStream: () => void;
  onDismiss?: () => void;
}

const DEFAULT_VISIBLE_MESSAGES = 4;

function formatProviderName(provider: string | undefined): string {
  if (!provider) {
    return "Ollama";
  }
  if (provider.toLowerCase() === "ollama") {
    return "Ollama";
  }
  return provider;
}

export function AssistantResponseCard({
  messages,
  streamingText,
  streaming,
  aiStatus,
  activeModel,
  streamWarning,
  onClear,
  onStopStream,
  onDismiss,
}: AssistantResponseCardProps) {
  const [showFullHistory, setShowFullHistory] = useState(false);

  const showCard = messages.length > 0 || streaming;
  if (!showCard) {
    return null;
  }

  const hasHiddenHistory = messages.length > DEFAULT_VISIBLE_MESSAGES;
  const visibleMessages = showFullHistory
    ? messages
    : messages.slice(-DEFAULT_VISIBLE_MESSAGES);

  const lastAssistantMessage = [...messages]
    .reverse()
    .find((msg) => msg.role === "assistant" && msg.model);

  const resolvedModel =
    activeModel ?? lastAssistantMessage?.model ?? aiStatus?.configured_model ?? "Ollama";
  const providerLabel = formatProviderName(aiStatus?.provider);
  const localityLabel =
    aiStatus?.capabilities.local === false ? "Chmura" : "Lokalnie";
  const warningText = streamWarning ?? aiStatus?.routing_warning ?? null;

  return (
    <section
      aria-label="Odpowiedź lokalnego AI"
      data-testid="ai-conversation-card"
      className={`aether-tile-enter w-full rounded-2xl border bg-[#191A20] p-5 shadow-xl transition-colors ${
        streaming ? "border-[#9275E8]/45" : "border-white/10"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/10 pb-3">
        <div className="min-w-0 flex-1">
          <p className="text-[11px] uppercase tracking-wider text-[#F2F2F5]/45">
            Rozmowa AI · {providerLabel}
          </p>
          <h2
            data-testid="chat-model-label"
            className="mt-0.5 truncate text-sm font-semibold text-[#F2F2F5]"
          >
            {resolvedModel}
          </h2>
          <p className="mt-0.5 text-[11px] text-[#F2F2F5]/60">
            {streaming
              ? "Generowanie odpowiedzi na żywo..."
              : "Kontekst rozmowy zapisany lokalnie"}
          </p>
        </div>

        <span
          data-testid="chat-status-badge"
          className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-medium ${
            streaming
              ? "bg-[#9275E8]/25 text-[#D4C7FC]"
              : "bg-[#9275E8]/15 text-[#C5B4FA]"
          }`}
        >
          {streaming ? "Strumień" : localityLabel}
        </span>
      </div>

      {warningText && (
        <p className="mt-3 rounded-xl border border-[#E5A93C]/30 bg-[#E5A93C]/10 px-3 py-2 text-xs text-[#F2C97D]">
          {warningText}
        </p>
      )}

      <div
        data-testid="chat-messages-list"
        className="mt-3 max-h-72 space-y-2.5 overflow-y-auto pr-0.5 text-xs"
      >
        {visibleMessages.map((msg) => (
          <div
            key={msg.id}
            data-message-role={msg.role}
            className={`rounded-xl px-3.5 py-2.5 ${
              msg.role === "user"
                ? "border border-white/5 bg-[#101114] text-[#F2F2F5]/85"
                : "border border-[#9275E8]/25 bg-[#9275E8]/10 text-[#F2F2F5]"
            }`}
          >
            <span className="mb-1 block text-[10px] uppercase tracking-wider text-[#F2F2F5]/45">
              {msg.role === "user" ? "Ty" : `AETHER (${msg.model ?? resolvedModel})`}
            </span>
            <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>
          </div>
        ))}

        {streaming && (
          <div
            data-testid="ai-streaming-bubble"
            className="rounded-xl border border-[#9275E8]/40 bg-[#9275E8]/10 px-3.5 py-2.5 text-[#F2F2F5]"
          >
            <span className="mb-1 block text-[10px] uppercase tracking-wider text-[#C5B4FA]">
              AETHER ({resolvedModel} · strumień)
            </span>
            <p className="whitespace-pre-wrap leading-relaxed">
              {streamingText || "Oczekiwanie na pierwszy token..."}
            </p>
          </div>
        )}
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-3">
        <div className="flex items-center gap-2">
          {hasHiddenHistory ? (
            <button
              type="button"
              data-testid="chat-history-toggle"
              onClick={() => setShowFullHistory((prev) => !prev)}
              aria-expanded={showFullHistory}
              className="rounded-lg border border-white/10 bg-[#101114] px-3 py-1.5 text-xs font-medium text-[#F2F2F5]/85 transition hover:border-[#9275E8]/50 hover:text-[#F2F2F5]"
            >
              {showFullHistory
                ? "Pokaż ostatnie"
                : `Pełna historia (${messages.length})`}
            </button>
          ) : (
            <span className="text-[11px] text-[#F2F2F5]/45">
              {messages.length > 0 ? `${messages.length} wiad.` : "Aktywna sesja"}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {streaming ? (
            <button
              type="button"
              onClick={onStopStream}
              className="rounded-lg border border-[#E05A6D]/40 bg-[#E05A6D]/15 px-3 py-1.5 text-xs font-medium text-[#F4A6B0] transition hover:bg-[#E05A6D]/25"
            >
              Zatrzymaj
            </button>
          ) : (
            <>
              <button
                type="button"
                onClick={onClear}
                className="rounded-lg border border-white/10 bg-[#101114] px-3 py-1.5 text-xs font-medium text-[#F2F2F5]/80 transition hover:border-[#9275E8]/50 hover:text-[#F2F2F5]"
              >
                Wyczyść kontekst
              </button>
              {onDismiss && (
                <button
                  type="button"
                  data-testid="dismiss-chat-btn"
                  onClick={onDismiss}
                  className="rounded-lg border border-white/10 bg-[#101114] px-2.5 py-1.5 text-xs font-medium text-[#F2F2F5]/65 transition hover:border-[#9275E8]/50 hover:text-[#F2F2F5]"
                >
                  Ukryj
                </button>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
