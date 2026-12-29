import { useState, type ReactNode } from "react";
import type { AIStatusResponse, ConversationMessage } from "../types/system";
import { SpeakerIcon } from "./icons";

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
  onSpeak?: (text: string) => void;
  /** Quick follow-ups shown under the latest reply. */
  chips?: ReactNode;
}

const DEFAULT_VISIBLE_MESSAGES = 4;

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
  onSpeak,
  chips,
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
    .find((msg) => msg.role === "assistant");

  const resolvedModel =
    activeModel ??
    lastAssistantMessage?.model ??
    aiStatus?.selected_model ??
    aiStatus?.configured_model ??
    "gemini-3.5-flash-lite";

  const warningText = streamWarning ?? aiStatus?.warning ?? null;

  return (
    <section
      aria-label="Odpowiedź AI (Google Gemini)"
      data-testid="ai-conversation-card"
      className={`aether-tile-enter aether-tactical-panel aether-chamfer w-full border bg-[#13151B] p-5 transition-colors ${
        streaming ? "border-accent-soft/70" : "border-white/15"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/10 pb-3">
        <div className="min-w-0 flex-1">
          <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-accent-soft">
            Rozmowa AI · Google Gemini
          </p>
          <h2
            data-testid="chat-model-label"
            className="mt-0.5 truncate font-mono text-sm font-semibold text-[#F2F2F5]"
          >
            {resolvedModel}
          </h2>
          <p className="mt-0.5 text-[11px] text-[#F2F2F5]/60">
            {streaming
              ? "Generowanie odpowiedzi (Gemini API) · narzędzia i R0–R4 działają lokalnie..."
              : "Gemini API (maskowanie sekretów) · wykonywanie narzędzi i R0–R4 w 100% lokalnie"}
          </p>
        </div>

        <div className="flex shrink-0 flex-col items-end gap-1">
          <span
            data-testid="chat-status-badge"
            className={`rounded-[2px] border px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] ${
              streaming
                ? "border-accent-soft/70 bg-accent/25 text-accent-pale"
                : "border-accent/40 bg-accent/15 text-accent-text"
            }`}
          >
            {streaming ? "Strumień · Gemini" : "Gemini API"}
          </span>
        </div>
      </div>

      {warningText && (
        <p className="mt-3 rounded-[3px] border border-[#E5A93C]/40 bg-[#E5A93C]/10 px-3 py-2 text-xs text-[#F2C97D]">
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
            className={`rounded-[3px] border border-l-2 px-3.5 py-2.5 ${
              msg.role === "user"
                ? "border-white/10 border-l-white/30 bg-[#0A0B0E] text-[#F2F2F5]/85"
                : "border-accent/35 border-l-accent-soft bg-[#181A22] text-[#F2F2F5]"
            }`}
          >
            <span className="mb-1 block font-mono text-[10px] uppercase tracking-[0.14em] text-[#F2F2F5]/50">
              {msg.role === "user" ? "Ty" : `AETHER · Gemini (${msg.model ?? resolvedModel})`}
            </span>
            <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>
            {onSpeak && msg.role === "assistant" && (
              <button
                type="button"
                data-testid="speak-message-btn"
                aria-label="Przeczytaj odpowiedź na głos"
                title="Przeczytaj na głos"
                onClick={() => onSpeak(msg.content)}
                className="mt-1.5 text-[#F2F2F5]/55 transition hover:text-white"
              >
                <SpeakerIcon />
              </button>
            )}
          </div>
        ))}

        {streaming && (
          <div
            data-testid="ai-streaming-bubble"
            className="rounded-[3px] border border-accent-soft/55 border-l-2 border-l-accent-soft bg-[#181A22] px-3.5 py-2.5 text-[#F2F2F5]"
          >
            <span className="mb-1 block font-mono text-[10px] uppercase tracking-[0.14em] text-accent-text">
              AETHER · Gemini ({resolvedModel} · strumień)
            </span>
            <p className="whitespace-pre-wrap leading-relaxed">
              {streamingText || "Oczekiwanie na pierwszy token..."}
            </p>
          </div>
        )}
      </div>

      {!streaming && chips && <div className="mt-3">{chips}</div>}

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-3">
        <div className="flex items-center gap-2">
          {hasHiddenHistory ? (
            <button
              type="button"
              data-testid="chat-history-toggle"
              onClick={() => setShowFullHistory((prev) => !prev)}
              aria-expanded={showFullHistory}
              className="aether-cut-sm border border-white/15 bg-[#0A0B0E] px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/85 transition hover:border-accent-soft/70 hover:text-[#F2F2F5]"
            >
              {showFullHistory
                ? "Pokaż ostatnie"
                : `Pełna historia (${messages.length})`}
            </button>
          ) : (
            <span className="font-mono text-[10px] uppercase tracking-[0.12em] tabular-nums text-[#F2F2F5]/45">
              {messages.length > 0 ? `${messages.length} wiad.` : "Aktywna sesja"}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {streaming ? (
            <button
              type="button"
              onClick={onStopStream}
              className="aether-cut-sm border border-[#E05A6D]/55 bg-[#E05A6D]/15 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/25"
            >
              Zatrzymaj
            </button>
          ) : (
            <>
              <button
                type="button"
                onClick={onClear}
                className="aether-cut-sm border border-white/15 bg-[#0A0B0E] px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/80 transition hover:border-accent-soft/70 hover:text-[#F2F2F5]"
              >
                Nowa rozmowa
              </button>
              {onDismiss && (
                <button
                  type="button"
                  data-testid="dismiss-chat-btn"
                  onClick={onDismiss}
                  className="aether-cut-sm border border-white/15 bg-[#0A0B0E] px-2.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/65 transition hover:border-accent-soft/70 hover:text-[#F2F2F5]"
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
