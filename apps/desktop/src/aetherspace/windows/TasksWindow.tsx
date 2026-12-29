import { useState, type FormEvent } from "react";
import type { ArWindowProps } from "../registry";
import { useArState } from "../store";
import { AR_BUTTON, AR_FIELD } from "./shared";

export function TasksWindow({ store }: ArWindowProps) {
  const { tasks, taskNote } = useArState(store);
  const [draft, setDraft] = useState("");
  const done = tasks.filter((task) => task.done).length;

  const add = (e: FormEvent) => {
    e.preventDefault();
    store.addTask(draft);
    setDraft("");
  };

  return (
    <div className="flex h-full flex-col gap-2.5 text-[13px]">
      <form onSubmit={add} className="flex gap-2">
        <input
          aria-label="Nowe zadanie"
          maxLength={200}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Nowe zadanie"
          className={AR_FIELD}
        />
        <button type="submit" disabled={!draft.trim()} className={AR_BUTTON}>
          Dodaj
        </button>
      </form>
      <ul className="min-h-0 flex-1 space-y-1 overflow-auto [scrollbar-width:thin]">
        {tasks.length === 0 && <li className="py-3 text-white/50">Lista jest pusta.</li>}
        {tasks.map((task) => (
          <li key={task.id}>
            <button
              type="button"
              role="checkbox"
              aria-checked={task.done}
              onClick={() => store.toggleTask(task.id)}
              className="aether-ar-target flex min-h-12 w-full items-center gap-3 rounded-xl px-2 text-left hover:bg-white/8"
            >
              <span
                aria-hidden="true"
                className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border text-base ${
                  task.done ? "border-[#7B3FE4] bg-[#7B3FE4]" : "border-white/35"
                }`}
              >
                {task.done && "✓"}
              </span>
              <span className={`min-w-0 break-words ${task.done ? "text-white/45 line-through" : ""}`}>
                {task.text}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {done > 0 && (
        <button type="button" onClick={() => store.removeDoneTasks()} className={AR_BUTTON}>
          Usuń ukończone ({done})
        </button>
      )}
      <textarea
        aria-label="Szybka notatka"
        rows={2}
        maxLength={2000}
        value={taskNote}
        onChange={(e) => store.setTaskNote(e.target.value)}
        placeholder="Szybka notatka"
        className={`${AR_FIELD} shrink-0 resize-none`}
      />
      <p className="text-xs text-white/50">Znika po zamknięciu AETHER.</p>
    </div>
  );
}
