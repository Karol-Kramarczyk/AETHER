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
      className="aether-card space-y-3 border border-edge bg-surface p-4 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-[11px] font-semibold text-accent-soft">
            Pamięć lokalna AETHER (Etap 7)
          </h2>
          <p className="mt-1 text-fg/70">
            Preferencje użytkownika, pamięć projektowa, systemowa oraz wyszukiwanie wcześniejszych zadań (bez sekretów)
          </p>
        </div>
        <button
          type="button"
          data-testid="refresh-memory-btn"
          disabled={busy}
          onClick={() => void onRefreshProbes()}
          className="rounded-lg border border-accent/60 bg-accent/20 px-3 py-1.5 text-[11px] font-semibold text-accent-pale transition hover:bg-accent/35 disabled:opacity-50"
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
              className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold tabular-nums transition ${
                activeTab === tab.id
                  ? "bg-accent text-on-accent"
                  : "border border-edge bg-canvas text-fg/75 hover:border-accent-soft/60"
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
            className="rounded-lg border border-danger/50 bg-danger/12 px-2.5 py-1 text-[11px] font-semibold text-danger-text hover:bg-danger/25 disabled:opacity-50"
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
          className="min-w-0 flex-1 rounded-lg border border-edge bg-canvas px-3 py-1.5 text-xs text-fg placeholder:text-muted focus:border-accent-soft focus:outline-none"
        />
        <button
          type="submit"
          disabled={busy}
          className="rounded-lg border border-edge bg-canvas px-3 py-1.5 text-[11px] font-semibold text-fg/85 hover:border-accent-soft/70 disabled:opacity-50"
        >
          Szukaj
        </button>
      </form>

      {activeTab !== "tasks" && (
        <form
          onSubmit={(e) => void handleCreateSubmit(e)}
          className="grid gap-2 rounded-lg border border-edge bg-canvas p-3 @lg:grid-cols-3"
        >
          <input
            type="text"
            value={newKey}
            onChange={(e) => setNewKey(e.target.value)}
            aria-label="Klucz wpisu pamięci"
            placeholder="Klucz (np. styl_raportow)"
            className="rounded-lg border border-edge bg-surface px-2.5 py-1.5 text-xs text-fg placeholder:text-muted focus:border-accent-soft focus:outline-none"
          />
          <input
            type="text"
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            aria-label="Tytuł wpisu pamięci"
            placeholder="Tytuł preferencji"
            className="rounded-lg border border-edge bg-surface px-2.5 py-1.5 text-xs text-fg placeholder:text-muted focus:border-accent-soft focus:outline-none"
          />
          <div className="flex gap-2">
            <input
              type="text"
              value={newContent}
              onChange={(e) => setNewContent(e.target.value)}
              aria-label="Treść wpisu pamięci"
              placeholder="Treść (bez haseł i tokenów)"
              className="min-w-0 flex-1 rounded-lg border border-edge bg-surface px-2.5 py-1.5 text-xs text-fg placeholder:text-muted focus:border-accent-soft focus:outline-none"
            />
            <button
              type="submit"
              disabled={busy || !newKey.trim() || !newTitle.trim() || !newContent.trim()}
              className="rounded-lg shrink-0 bg-accent px-3 py-1.5 text-[11px] font-semibold text-on-accent transition hover:bg-accent-soft disabled:opacity-40"
            >
              Dodaj
            </button>
          </div>
        </form>
      )}

      {activeTab !== "tasks" && (
        <ul className="space-y-2" data-testid="memory-entries-list">
          {entries.length === 0 && (
            <li className="rounded-lg border border-edge bg-canvas p-3 text-center text-muted">
              Brak wpisów pamięci w wybranym widoku.
            </li>
          )}
          {entries.map((entry) => {
            const isEditing = editingId === entry.id;
            return (
              <li
                key={entry.id}
                className="space-y-2 rounded-lg border border-edge bg-canvas p-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-lg border border-accent/45 bg-accent/20 px-1.5 py-0.5 text-[11px] font-semibold text-accent-text">
                      {CATEGORY_LABELS[entry.category]}
                    </span>
                    <span className="font-medium text-fg">{entry.title}</span>
                    <span
                      className={`rounded-lg px-2 py-0.5 text-[11px] ${
                        entry.confirmed
                          ? "bg-ok/20 text-ok-text"
                          : "bg-warn/20 text-warn-text"
                      }`}
                    >
                      {entry.confirmed ? "Potwierdzone" : "Wniosek AETHER"}
                    </span>
                    {entry.is_stale && (
                      <span className="rounded-lg bg-warn/20 px-2 py-0.5 text-[11px] text-warn-text">
                        Nieaktualne
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2 text-[11px] ">
                    {!isEditing && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => startEdit(entry)}
                        className="text-accent-text hover:underline disabled:opacity-40"
                      >
                        Edytuj
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onDelete(entry.id)}
                      className="text-danger-text hover:underline disabled:opacity-40"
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
                      className="w-full rounded-lg border border-edge bg-surface px-2.5 py-1.5 text-xs text-fg"
                    />
                    <textarea
                      aria-label="Edytuj treść wpisu"
                      rows={2}
                      value={editContent}
                      onChange={(e) => setEditContent(e.target.value)}
                      className="w-full rounded-lg border border-edge bg-surface px-2.5 py-1.5 text-xs text-fg"
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="flex items-center gap-1.5 text-[11px] text-fg/75">
                        <input
                          type="checkbox"
                          checked={editConfirmed}
                          onChange={(e) => setEditConfirmed(e.target.checked)}
                          className="accent-accent"
                        />
                        Informacja potwierdzona
                      </label>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="rounded-lg border border-edge px-2.5 py-1 text-[11px] text-fg/75"
                        >
                          Anuluj
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void saveEdit(entry.id)}
                          className="rounded-lg bg-accent px-2.5 py-1 text-[11px] font-semibold text-on-accent"
                        >
                          Zapisz
                        </button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <>
                    <p className="text-fg/80">{entry.content}</p>
                    <p className="font-mono text-[10px] tabular-nums text-muted">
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
            <li className="rounded-lg border border-edge bg-canvas p-3 text-center text-muted">
              Brak wcześniejszych zadań pasujących do zapytania.
            </li>
          )}
          {matchingTasks.map((t) => (
            <li
              key={t.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge bg-canvas p-3"
            >
              <div className="min-w-0 flex-1">
                <p className="font-medium text-fg">{t.title}</p>
                <p className="truncate text-[11px] text-muted">„{t.command}”</p>
              </div>
              <span className="shrink-0 text-[11px] tabular-nums text-muted">
                {t.status} · {t.progress.completed_steps}/{t.progress.total_steps}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
