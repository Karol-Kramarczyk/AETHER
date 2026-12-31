import { useState, type ReactNode } from "react";
import type { AIStatusResponse, ConversationMessage } from "../types/system";
import { AetherBrandMark } from "./AetherBrandMark";
import { PenIcon } from "./icons";
import { ReplyText } from "./ReplyText";

interface AssistantResponseCardProps {
  messages: ConversationMessage[];
  streamingText: string;
  streaming: boolean;
  aiStatus: AIStatusResponse | null;
  activeModel?: string | null;
  streamWarning?: string | null;
  /** Row of actions under a reply; `latest` is always visible. */
  renderActions?: (reply: ConversationMessage, question: string | null, latest: boolean) => ReactNode;
  /** Puts a sent question back into the command field. */
  onEdit?: (text: string) => void;
}

const DEFAULT_VISIBLE_MESSAGES = 4;
const QUIET = "text-[11px] text-muted hover:text-fg";

/** The conversation: questions in pills on the right, replies as plain text without a frame. */
export function AssistantResponseCard({
  messages,
  streamingText,
  streaming,
  aiStatus,
  activeModel,
  streamWarning,
  renderActions,
  onEdit,
}: AssistantResponseCardProps) {
  const [showFullHistory, setShowFullHistory] = useState(false);
  if (messages.length === 0 && !streaming) {
    return null;
  }

  const hasHiddenHistory = messages.length > DEFAULT_VISIBLE_MESSAGES;
  const firstVisible = showFullHistory ? 0 : Math.max(0, messages.length - DEFAULT_VISIBLE_MESSAGES);
  const visibleMessages = messages.slice(firstVisible);
  // The reply starts after the question is on screen and ends as the last message, never as both at once.
  const writing = streaming && messages[messages.length - 1]?.role === "user";
  // Older messages that are only unfolded do not all move at once.
  const enter = (at: number) => (at >= messages.length - DEFAULT_VISIBLE_MESSAGES ? "aether-tile-enter " : "");
  const resolvedModel =
    activeModel ??
    [...messages].reverse().find((msg) => msg.role === "assistant")?.model ??
    aiStatus?.selected_model ??
    aiStatus?.configured_model ??
    "gemini-3.5-flash-lite";
  const warningText = streamWarning ?? aiStatus?.warning ?? null;

  return (
    <section aria-label="Rozmowa z AETHER" data-testid="ai-conversation-card" className="w-full space-y-6 text-sm">
      {hasHiddenHistory && (
        <button
          type="button"
          data-testid="chat-history-toggle"
          onClick={() => setShowFullHistory((prev) => !prev)}
          aria-expanded={showFullHistory}
          className={`mx-auto block ${QUIET}`}
        >
          {showFullHistory ? "Pokaż ostatnie" : `Pokaż wcześniejsze wiadomości (${messages.length})`}
        </button>
      )}

      {/* Keys are places in the conversation: a finished reply keeps the element it was written in, so it enters once. */}
      <div key={messages[0]?.id} data-testid="chat-messages-list" className="space-y-6">
        {[
          ...visibleMessages.map((msg, index) => {
            const at = firstVisible + index;
            return msg.role === "user" ? (
              <div key={at} data-message-role="user" className={`${enter(at)}group flex items-center justify-end gap-1`}>
                {onEdit && (
                  <button
                    type="button"
                    aria-label="Edytuj i wyślij ponownie"
                    data-tip="Edytuj i wyślij ponownie"
                    onClick={() => onEdit(msg.content)}
                    className="aether-tip shrink-0 rounded-full p-1.5 text-muted opacity-0 transition group-focus-within:opacity-100 group-hover:opacity-100 hover:text-fg"
                  >
                    <PenIcon />
                  </button>
                )}
                <p className="max-w-[82%] rounded-2xl border border-edge bg-tint/8 px-4 py-2.5 leading-relaxed break-words whitespace-pre-wrap select-text">
                  {msg.content}
                </p>
              </div>
            ) : (
              <div key={at} data-message-role={msg.role} className={`${enter(at)}group flex items-start gap-2.5`}>
                {msg.role === "assistant" && <AetherBrandMark size={20} className="mt-0.5" />}
                <div className="min-w-0 flex-1 space-y-2.5">
                  <ReplyText text={msg.content} />
                  {msg.role === "assistant" &&
                    renderActions?.(
                      msg,
                      messages[at - 1]?.role === "user" ? messages[at - 1].content : null,
                      !streaming && at === messages.length - 1
                    )}
                </div>
              </div>
            );
          }),
          writing && (
            <div key={messages.length} data-testid="ai-streaming-bubble" className="aether-tile-enter group flex items-start gap-2.5">
              <AetherBrandMark size={20} state={streamingText ? "speaking" : "thinking"} className="mt-0.5" />
              <div className="min-w-0 flex-1 space-y-2.5">
                {streamingText ? (
                  <ReplyText text={streamingText} />
                ) : (
                  <p className="text-muted">AETHER pisze odpowiedź…</p>
                )}
              </div>
            </div>
          ),
        ]}
      </div>

      {warningText && <p className="text-xs text-warn-text">{warningText}</p>}

      {!streaming && (
        <p data-testid="chat-model-label" className="text-[11px] text-muted">
          {resolvedModel}
        </p>
      )}
    </section>
  );
}
