import { useState, type FormEvent } from "react";
import type { MemoryCategory, MemoryEntryRecord, MemoryListResponse } from "../types/system";
import { formatTimestamp } from "./TaskTile";

interface MemorySettingsCardProps {
  memoryData: MemoryListResponse | null;
  busy: boolean;
  onFilter: (category?: MemoryCategory, query?: string) => Promise<void> | void;
  onCreate: (payload: {
    category: MemoryCategory;
    key: string;
    title: string;
    content: string;
  }) => Promise<void> | void;
  onUpdate: (
    entryId: string,
    payload: { title?: string; content?: string; confirmed?: boolean }
  ) => Promise<void> | void;
  onDelete: (entryId: string) => Promise<void> | void;
  onClearCategory: (category: MemoryCategory) => Promise<void> | void;
  onRefreshProbes: () => Promise<void> | void;
}

type FilterTab = "all" | MemoryCategory | "tasks";

const CATEGORY_LABELS: Record<MemoryCategory, string> = {
  user: "Użytkownik",
  project: "Projekt",
  system: "System",
};

export function MemorySettingsCard({
  memoryData,
  busy,
  onFilter,
  onCreate,
  onUpdate,
  onDelete,
  onClearCategory,
  onRefreshProbes,
}: MemorySettingsCardProps) {
  const [activeTab, setActiveTab] = useState<FilterTab>("all");
  const [searchQuery, setSearchQuery] = useState("");

  const [newKey, setNewKey] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [newContent, setNewContent] = useState("");

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editContent, setEditContent] = useState("");
  const [editConfirmed, setEditConfirmed] = useState(true);

  const applyFilter = (tab: FilterTab, q: string) => {
    const cat = tab === "all" || tab === "tasks" ? undefined : tab;
    void onFilter(cat, q);
  };

  const handleTabChange = (tab: FilterTab) => {
    setActiveTab(tab);
    applyFilter(tab, searchQuery);
  };

  const handleSearchSubmit = (e: FormEvent) => {
    e.preventDefault();
    applyFilter(activeTab, searchQuery);
  };

  const handleCreateSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!newKey.trim() || !newTitle.trim() || !newContent.trim()) {
      return;
    }
    await onCreate({
      category: "user",
      key: newKey.trim(),
      title: newTitle.trim(),
      content: newContent.trim(),
    });
    setNewKey("");
    setNewTitle("");
    setNewContent("");
  };

  const startEdit = (entry: MemoryEntryRecord) => {
    setEditingId(entry.id);
    setEditTitle(entry.title);
    setEditContent(entry.content);
    setEditConfirmed(entry.confirmed);
  };

  const saveEdit = async (entryId: string) => {
    if (!editTitle.trim() || !editContent.trim()) {
      return;
    }
    await onUpdate(entryId, {
      title: editTitle.trim(),
      content: editContent.trim(),
      confirmed: editConfirmed,
    });
    setEditingId(null);
  };

  const counts = memoryData?.counts ?? { user: 0, project: 0, system: 0, tasks: 0 };
  const entries = memoryData?.entries ?? [];
  const matchingTasks = memoryData?.matching_tasks ?? [];

  return (
    <div
      data-testid="memory-manager-card"
      className="aether-tactical-panel aether-chamfer space-y-3 border border-white/15 bg-[#13151B] p-4 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#9275E8]">
            Pamięć lokalna AETHER (Etap 7)
          </h2>
          <p className="mt-1 text-[#F2F2F5]/70">
            Preferencje użytkownika, pamięć projektowa, systemowa oraz wyszukiwanie wcześniejszych zadań (bez sekretów)
          </p>
        </div>
        <button
          type="button"
          data-testid="refresh-memory-btn"
          disabled={busy}
          onClick={() => void onRefreshProbes()}
          className="aether-cut-sm border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#D4C7FC] transition hover:bg-[#7B3FE4]/35 disabled:opacity-50"
        >
          Odśwież system i projekt
        </button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              { id: "all", label: `Wszystkie (${counts.user + counts.project + counts.system})` },
              { id: "user", label: `Użytkownik (${counts.user})` },
              { id: "project", label: `Projekt (${counts.project})` },
              { id: "system", label: `System (${counts.system})` },
              { id: "tasks", label: `Zadania (${counts.tasks})` },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => handleTabChange(tab.id)}
              className={`aether-cut-sm px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] tabular-nums transition ${
                activeTab === tab.id
                  ? "bg-[#7B3FE4] text-[#F2F2F5]"
                  : "border border-white/15 bg-[#0A0B0E] text-[#F2F2F5]/75 hover:border-[#9275E8]/60"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {(activeTab === "user" || activeTab === "project" || activeTab === "system") && (
          <button
            type="button"
            data-testid="clear-memory-category-btn"
            disabled={busy}
            onClick={() => void onClearCategory(activeTab)}
            className="aether-cut-sm border border-[#E05A6D]/50 bg-[#E05A6D]/12 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#F4A6B0] hover:bg-[#E05A6D]/25 disabled:opacity-50"
          >
            Wyczyść kategorię: {CATEGORY_LABELS[activeTab]}
          </button>
        )}
      </div>

      <form onSubmit={handleSearchSubmit} className="flex gap-2">
        <input
          type="text"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          aria-label="Szukaj w pamięci i zadaniach"
          placeholder="Szukaj we wspomnieniach, projektach i wcześniejszych zadaniach..."
          className="min-w-0 flex-1 rounded-[3px] border border-white/15 bg-[#0A0B0E] px-3 py-1.5 text-xs text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:border-[#9275E8] focus:outline-none"
        />
        <button
          type="submit"
          disabled={busy}
          className="aether-cut-sm border border-white/15 bg-[#0A0B0E] px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/85 hover:border-[#9275E8]/70 disabled:opacity-50"
        >
          Szukaj
        </button>
      </form>

      {activeTab !== "tasks" && (
        <form
          onSubmit={(e) => void handleCreateSubmit(e)}
          className="grid gap-2 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 sm:grid-cols-3"
        >
          <input
            type="text"
            value={newKey}
            onChange={(e) => setNewKey(e.target.value)}
            aria-label="Klucz wpisu pamięci"
            placeholder="Klucz (np. styl_raportow)"
            className="rounded-[3px] border border-white/15 bg-[#13151B] px-2.5 py-1.5 text-xs text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:border-[#9275E8] focus:outline-none"
          />
          <input
            type="text"
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            aria-label="Tytuł wpisu pamięci"
            placeholder="Tytuł preferencji"
            className="rounded-[3px] border border-white/15 bg-[#13151B] px-2.5 py-1.5 text-xs text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:border-[#9275E8] focus:outline-none"
          />
          <div className="flex gap-2">
            <input
              type="text"
              value={newContent}
              onChange={(e) => setNewContent(e.target.value)}
              aria-label="Treść wpisu pamięci"
              placeholder="Treść (bez haseł i tokenów)"
              className="min-w-0 flex-1 rounded-[3px] border border-white/15 bg-[#13151B] px-2.5 py-1.5 text-xs text-[#F2F2F5] placeholder:text-[#F2F2F5]/35 focus:border-[#9275E8] focus:outline-none"
            />
            <button
              type="submit"
              disabled={busy || !newKey.trim() || !newTitle.trim() || !newContent.trim()}
              className="aether-cut-sm shrink-0 bg-[#7B3FE4] px-3 py-1.5 font-mono text-[10px] font-bold uppercase tracking-[0.12em] text-[#F2F2F5] transition hover:bg-[#9275E8] disabled:opacity-40"
            >
              Dodaj
            </button>
          </div>
        </form>
      )}

      {activeTab !== "tasks" && (
        <ul className="space-y-2" data-testid="memory-entries-list">
          {entries.length === 0 && (
            <li className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-center text-[#F2F2F5]/50">
              Brak wpisów pamięci w wybranym widoku.
            </li>
          )}
          {entries.map((entry) => {
            const isEditing = editingId === entry.id;
            return (
              <li
                key={entry.id}
                className="space-y-2 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-[2px] border border-[#7B3FE4]/45 bg-[#7B3FE4]/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#C5B4FA]">
                      {CATEGORY_LABELS[entry.category]}
                    </span>
                    <span className="font-medium text-[#F2F2F5]">{entry.title}</span>
                    <span
                      className={`rounded-[2px] px-2 py-0.5 font-mono text-[10px] uppercase tracking-[0.08em] ${
                        entry.confirmed
                          ? "bg-[#5AC89A]/20 text-[#7FDAB3]"
                          : "bg-[#E5A93C]/20 text-[#F2C97D]"
                      }`}
                    >
                      {entry.confirmed ? "Potwierdzone" : "Wniosek AETHER"}
                    </span>
                    {entry.is_stale && (
                      <span className="rounded-[2px] bg-[#E5A93C]/20 px-2 py-0.5 font-mono text-[10px] uppercase tracking-[0.08em] text-[#F2C97D]">
                        Nieaktualne
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.1em]">
                    {!isEditing && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => startEdit(entry)}
                        className="text-[#C5B4FA] hover:underline disabled:opacity-40"
                      >
                        Edytuj
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onDelete(entry.id)}
                      className="text-[#F4A6B0] hover:underline disabled:opacity-40"
                    >
                      Usuń
                    </button>
                  </div>
                </div>

                {isEditing ? (
                  <div className="space-y-2 pt-1">
                    <input
                      type="text"
                      aria-label="Edytuj tytuł wpisu"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      className="w-full rounded-[3px] border border-white/15 bg-[#13151B] px-2.5 py-1.5 text-xs text-[#F2F2F5]"
                    />
                    <textarea
                      aria-label="Edytuj treść wpisu"
                      rows={2}
                      value={editContent}
                      onChange={(e) => setEditContent(e.target.value)}
                      className="w-full rounded-[3px] border border-white/15 bg-[#13151B] px-2.5 py-1.5 text-xs text-[#F2F2F5]"
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="flex items-center gap-1.5 text-[11px] text-[#F2F2F5]/75">
                        <input
                          type="checkbox"
                          checked={editConfirmed}
                          onChange={(e) => setEditConfirmed(e.target.checked)}
                          className="accent-[#7B3FE4]"
                        />
                        Informacja potwierdzona
                      </label>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="aether-cut-sm border border-white/15 px-2.5 py-1 font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/75"
                        >
                          Anuluj
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void saveEdit(entry.id)}
                          className="aether-cut-sm bg-[#7B3FE4] px-2.5 py-1 font-mono text-[10px] font-bold uppercase tracking-[0.1em] text-[#F2F2F5]"
                        >
                          Zapisz
                        </button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <>
                    <p className="text-[#F2F2F5]/80">{entry.content}</p>
                    <p className="font-mono text-[10px] tabular-nums text-[#F2F2F5]/45">
                      Źródło: <code>{entry.source}</code> · Klucz: <code>{entry.key}</code>
                      {entry.verified_at ? ` · Sprawdzone: ${formatTimestamp(entry.verified_at)}` : ""}
                    </p>
                  </>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {activeTab === "tasks" && (
        <ul className="space-y-1.5" data-testid="memory-tasks-list">
          {matchingTasks.length === 0 && (
            <li className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-center text-[#F2F2F5]/50">
              Brak wcześniejszych zadań pasujących do zapytania.
            </li>
          )}
          {matchingTasks.map((t) => (
            <li
              key={t.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3"
            >
              <div className="min-w-0 flex-1">
                <p className="font-medium text-[#F2F2F5]">{t.title}</p>
                <p className="truncate text-[11px] text-[#F2F2F5]/60">„{t.command}”</p>
              </div>
              <span className="shrink-0 font-mono text-[10px] uppercase tracking-[0.1em] tabular-nums text-[#F2F2F5]/55">
                {t.status} · {t.progress.completed_steps}/{t.progress.total_steps}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
