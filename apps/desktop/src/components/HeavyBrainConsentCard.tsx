import type { HeavyBrainPromptInfo } from "../types/system";

export interface HeavyBrainConsentCardProps {
  prompt: HeavyBrainPromptInfo;
  busy?: boolean;
  hasPendingCommand?: boolean;
  onApprove?: (consentId: string) => void;
  onDeny?: (consentId: string) => void;
  onOpenSettings: () => void;
  onContinueLocal: () => void;
  onDismiss?: () => void;
}

const DEFAULT_LOCAL_EXECUTION_NOTICE =
  "Gemini wygeneruje wyłącznie plan lub kod skryptu. Walidacja AST, uprawnienia R0–R4 i wykonanie odbędą się w 100% lokalnie.";

const DEFAULT_SETTINGS_HINT =
  "Przejdź do Settings → Cloud AI (Gemini), aby dodać klucz API.";

export function HeavyBrainConsentCard({
  prompt,
  busy = false,
  hasPendingCommand = true,
  onApprove,
  onDeny,
  onOpenSettings,
  onContinueLocal,
  onDismiss,
}: HeavyBrainConsentCardProps) {
  if (prompt.status === "missing_api_key") {
    return (
      <section
        data-testid="heavy-brain-missing-key-card"
        data-heavy-brain-status="missing_api_key"
        aria-label="Konfiguracja klucza Gemini API dla Heavy Brain"
        className="aether-tile-enter aether-tactical-panel aether-chamfer w-full border border-[#7B3FE4]/60 bg-[#13151B] p-4 text-xs text-[#F2F2F5]"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1.5 rounded-[2px] border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-[#D4C7FC]">
                <span aria-hidden="true" className="h-1.5 w-1.5 rotate-45 bg-[#9275E8]" />
                Heavy Brain · Gemini API
              </span>
              <span className="rounded-[2px] border border-[#E5A93C]/50 bg-[#E5A93C]/15 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-[#F2C97D]">
                Brak klucza API
              </span>
            </div>
            <h3 className="text-sm font-semibold text-[#F2F2F5]">
              Klucz Google Gemini API nie jest jeszcze skonfigurowany
            </h3>
          </div>

          {onDismiss && (
            <button
              type="button"
              onClick={onDismiss}
              disabled={busy}
              aria-label="Zamknij komunikat Heavy Brain"
              className="aether-cut-sm border border-white/15 bg-[#0A0B0E] px-2 py-1 font-mono text-[11px] text-[#F2F2F5]/65 transition hover:border-[#9275E8]/70 hover:text-[#F2F2F5] disabled:opacity-50"
            >
              ✕
            </button>
          )}
        </div>

        <p className="mt-2.5 leading-relaxed text-[#F2F2F5]/80">
          {prompt.settings_hint || DEFAULT_SETTINGS_HINT}
        </p>

        {prompt.reason && (
          <div className="mt-3 rounded-[3px] border border-white/10 bg-[#0A0B0E] px-3 py-2 text-[11px] text-[#F2F2F5]/75">
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/50">
              Powód eskalacji:{" "}
            </span>
            <span data-testid="heavy-brain-reason" className="text-[#F2F2F5]/90">
              {prompt.reason}
            </span>
          </div>
        )}

        <div className="mt-2.5 flex flex-wrap items-center gap-3 text-[11px] text-[#F2F2F5]/60">
          <span>
            Model docelowy:{" "}
            <strong data-testid="heavy-brain-target-model" className="font-mono text-[#C5B4FA]">
              {prompt.target_model}
            </strong>
          </span>
          <span className="font-mono text-[10px] uppercase tracking-[0.08em]">
            Żadne dane nie zostały wysłane poza 127.0.0.1.
          </span>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-white/10 pt-3">
          <button
            type="button"
            data-testid="heavy-brain-open-settings-button"
            disabled={busy}
            onClick={onOpenSettings}
            className="aether-cut-sm bg-[#7B3FE4] px-3.5 py-1.5 font-mono text-[11px] font-bold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:bg-[#9275E8] disabled:opacity-50"
          >
            Otwórz Settings
          </button>
          <button
            type="button"
            data-testid="heavy-brain-continue-local-button"
            disabled={busy}
            onClick={onContinueLocal}
            className="aether-cut-sm border border-white/15 bg-[#0A0B0E] px-3.5 py-1.5 font-mono text-[11px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/85 transition hover:border-[#9275E8]/70 hover:text-[#F2F2F5] disabled:opacity-50"
          >
            {hasPendingCommand ? "Kontynuuj lokalnie" : "Zostań lokalnie"}
          </button>
        </div>
      </section>
    );
  }

  const consentId = prompt.consent_id ?? "";
  const localNotice = prompt.local_execution_notice || DEFAULT_LOCAL_EXECUTION_NOTICE;

  return (
    <section
      data-testid="heavy-brain-consent-card"
      data-heavy-brain-status="consent_required"
      aria-label="Wymagana zgoda R2 na wysłanie danych do Heavy Brain (Gemini API)"
      className="aether-tile-enter aether-tactical-panel aether-chamfer w-full border border-[#7B3FE4]/70 bg-[#13151B] p-4 text-xs text-[#F2F2F5]"
    >
      {/* Badges header */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span
            data-testid="heavy-brain-risk-badge"
            className="inline-flex items-center gap-1.5 rounded-[2px] border border-[#7B3FE4]/65 bg-[#7B3FE4]/25 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-[#D4C7FC]"
          >
            <span aria-hidden="true" className="h-1.5 w-1.5 rotate-45 bg-[#C5B4FA]" />
            {prompt.risk_level || "R2"} — Heavy Brain (Gemini API)
          </span>
          <span
            data-testid="heavy-brain-external-badge"
            className="inline-flex items-center gap-1.5 rounded-[2px] border border-[#E5A93C]/55 bg-[#E5A93C]/15 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-[#F7DC9E]"
          >
            <span aria-hidden="true" className="h-1.5 w-1.5 rotate-45 bg-[#E5A93C]" />
            Wysłanie poza 127.0.0.1
          </span>
        </div>

        <h3 className="text-sm font-semibold text-[#F2F2F5]">
          Wymagana zgoda przed eskalacją do modelu chmurowego
        </h3>
      </div>

      {/* Metadata: reason, target model, data scope */}
      <dl className="mt-3 space-y-1.5 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-[11px]">
        <div>
          <dt className="inline font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/55">
            Powód eskalacji:{" "}
          </dt>
          <dd data-testid="heavy-brain-reason" className="inline text-[#F2F2F5]/95">
            {prompt.reason}
          </dd>
        </div>
        <div>
          <dt className="inline font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/55">
            Model docelowy:{" "}
          </dt>
          <dd
            data-testid="heavy-brain-target-model"
            className="inline font-mono text-[#C5B4FA]"
          >
            {prompt.target_model}
          </dd>
          <span className="font-mono text-[#F2F2F5]/45"> ({prompt.target_provider})</span>
        </div>
        <div>
          <dt className="inline font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/55">
            Zakres danych:{" "}
          </dt>
          <dd data-testid="heavy-brain-data-summary" className="inline text-[#F2F2F5]/85">
            {prompt.data_summary}
          </dd>
        </div>
      </dl>

      {/* Exact masked preview of what will be sent */}
      <div className="mt-3 space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
            Dokładny podgląd treści do wysłania (po maskowaniu)
          </span>
          {prompt.redacted && (
            <span
              data-testid="heavy-brain-redacted-badge"
              className="inline-flex items-center gap-1 rounded-[2px] border border-[#5AC89A]/50 bg-[#5AC89A]/15 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] tabular-nums text-[#7FDAB3]"
            >
              Zamaskowano sekrety: {prompt.secrets_redacted_count}
            </span>
          )}
        </div>
        <pre
          data-testid="heavy-brain-sanitized-preview"
          className="max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-[3px] border border-[#7B3FE4]/40 bg-[#0A0B0E] p-3 font-mono text-[11px] leading-relaxed text-[#F2F2F5]/90"
        >
          {prompt.sanitized_preview || "(Brak treści do wysłania)"}
        </pre>
      </div>

      {/* Explicit 100% local security guarantee */}
      <div
        data-testid="heavy-brain-local-notice"
        className="mt-3 rounded-[3px] border border-[#7B3FE4]/35 bg-[#7B3FE4]/12 px-3 py-2 text-[11px] leading-relaxed text-[#D4C7FC]"
      >
        <strong className="font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]">
          Gwarancja lokalnego bezpieczeństwa:{" "}
        </strong>
        {localNotice}
      </div>

      {/* Action buttons */}
      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-white/10 pt-3">
        <button
          type="button"
          data-testid="heavy-brain-approve-button"
          disabled={busy || !consentId}
          onClick={() => onApprove?.(consentId)}
          className="aether-cut-sm bg-[#7B3FE4] px-3.5 py-1.5 font-mono text-[11px] font-bold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:bg-[#9275E8] disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy ? "Wysyłanie do Gemini..." : "Zezwól i wyślij do Gemini"}
        </button>
        <button
          type="button"
          data-testid="heavy-brain-deny-button"
          disabled={busy}
          onClick={() => onDeny?.(consentId)}
          className="aether-cut-sm border border-[#E05A6D]/55 bg-[#0A0B0E] px-3.5 py-1.5 font-mono text-[11px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/20 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Odrzuć (zostań lokalnie)
        </button>
      </div>
    </section>
  );
}
