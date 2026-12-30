import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ApprovalRequestRecord, TaskRecord } from "../types/system";
import { TaskTile } from "./TaskTile";

function makeApproval(overrides: Partial<ApprovalRequestRecord> = {}): ApprovalRequestRecord {
  return {
    id: "appr-sandbox-1",
    task_id: "task-sandbox-1",
    step_id: "step-sandbox-1",
    tool_name: "sandbox.run_ephemeral_script",
    operation_summary: "Uruchomienie jednorazowego skryptu Python w sandboxie",
    target_resources: ["C:\\Users\\Test\\workspace"],
    expected_effect: "Policz pliki CSV i wypisz sumę wierszy.\nBrak modyfikacji plików w katalogu roboczym.",
    risk_level: "R2",
    reversible: true,
    sends_data_externally: false,
    arguments: {
      code: [
        "from pathlib import Path",
        "files = sorted(Path('.').glob('*.csv'))",
        "print(f'Znaleziono {len(files)} plików CSV')",
      ].join("\n"),
      summary:
        "Skanuje katalog roboczy w poszukiwaniu plików CSV.\nWypisuje liczbę znalezionych plików bez modyfikacji dysku.",
      modifies_files: false,
      timeout_seconds: 10,
    },
    status: "pending",
    decision_reason: null,
    created_at: "2026-12-06T22:50:00Z",
    decided_at: null,
    consumed_at: null,
    ...overrides,
  };
}

function makeTask(overrides: Partial<TaskRecord> = {}): TaskRecord {
  const approval = makeApproval();
  return {
    id: "task-sandbox-1",
    session_id: "sess-123",
    command: "Policz pliki CSV w katalogu roboczym",
    title: "Analiza plików CSV (Sandbox)",
    task_type: "sandbox_script",
    status: "waiting_for_approval",
    current_step_index: 0,
    current_step: {
      id: "step-sandbox-1",
      task_id: "task-sandbox-1",
      step_index: 0,
      title: "Uruchomienie skryptu Python w sandboxie",
      description: "Jednorazowy skrypt analityczny",
      action_type: "tool_call",
      tool_name: "sandbox.run_ephemeral_script",
      status: "waiting_for_approval",
      result: null,
      error: null,
      started_at: "2026-12-06T22:50:00Z",
      completed_at: null,
    },
    steps: [
      {
        id: "step-sandbox-1",
        task_id: "task-sandbox-1",
        step_index: 0,
        title: "Uruchomienie skryptu Python w sandboxie",
        description: "Jednorazowy skrypt analityczny",
        action_type: "tool_call",
        tool_name: "sandbox.run_ephemeral_script",
        status: "waiting_for_approval",
        result: null,
        error: null,
        started_at: "2026-12-06T22:50:00Z",
        completed_at: null,
      },
    ],
    progress: { completed_steps: 0, total_steps: 1 },
    pending_approval: approval,
    created_at: "2026-12-06T22:50:00Z",
    started_at: "2026-12-06T22:50:00Z",
    completed_at: null,
    result: null,
    error: null,
    ...overrides,
  };
}

function renderTaskTile(
  task: TaskRecord,
  options: {
    decidingApproval?: boolean;
    onApprove?: (approvalId: string) => void;
    onDeny?: (approvalId: string) => void;
  } = {}
) {
  const onApprove = options.onApprove ?? vi.fn();
  const onDeny = options.onDeny ?? vi.fn();

  render(
    <TaskTile
      task={task}
      pausing={false}
      resuming={false}
      cancelling={false}
      decidingApproval={options.decidingApproval ?? false}
      onPause={vi.fn()}
      onResume={vi.fn()}
      onCancel={vi.fn()}
      onApprove={onApprove}
      onDeny={onDeny}
    />
  );

  return { onApprove, onDeny };
}

describe("SandboxScriptApproval inside TaskTile", () => {
  it("renders R2 read-only badge, isolation badge, 2-line summary, resources, and line-numbered code preview", () => {
    const task = makeTask();
    renderTaskTile(task);

    const prompt = screen.getByTestId("approval-prompt");
    expect(prompt).toHaveAttribute("data-approval-kind", "sandbox-script");

    expect(within(prompt).getByTestId("sandbox-risk-badge")).toHaveTextContent(
      "R2 — Tylko odczyt"
    );
    expect(within(prompt).getByTestId("sandbox-isolation-badge")).toHaveTextContent(
      "Python -I Sandbox · brak sieci"
    );

    const summary = within(prompt).getByTestId("sandbox-script-summary");
    expect(summary).toHaveTextContent("Skanuje katalog roboczy w poszukiwaniu plików CSV.");
    expect(summary).toHaveTextContent(
      "Wypisuje liczbę znalezionych plików bez modyfikacji dysku."
    );
    expect(summary.querySelectorAll("p")).toHaveLength(2);

    expect(within(prompt).getByTestId("sandbox-target-resources")).toHaveTextContent(
      "C:\\Users\\Test\\workspace"
    );

    const toggle = within(prompt).getByTestId("sandbox-code-toggle");
    expect(toggle).toHaveAttribute("aria-expanded", "true");

    const preview = within(prompt).getByTestId("sandbox-code-preview");
    expect(preview).toHaveTextContent("from pathlib import Path");
    expect(preview).toHaveTextContent("files = sorted(Path('.').glob('*.csv'))");
    expect(preview).toHaveTextContent("print(f'Znaleziono {len(files)} plików CSV')");
    expect(preview.querySelectorAll("[data-line-number]")).toHaveLength(3);
  });

  it("renders R3 file modification badge and falls back to expected_effect when arguments.summary is absent", () => {
    const task = makeTask({
      pending_approval: makeApproval({
        id: "appr-sandbox-r3",
        risk_level: "R3",
        reversible: false,
        expected_effect:
          "Tworzy plik raport.txt z podsumowaniem.\nNadpisuje istniejący raport w katalogu roboczym.\nTrzecia nadmiarowa linia.",
        arguments: {
          code: "from pathlib import Path\nPath('raport.txt').write_text('ok', encoding='utf-8')",
          modifies_files: true,
        },
      }),
    });

    renderTaskTile(task);

    const prompt = screen.getByTestId("approval-prompt");
    expect(within(prompt).getByTestId("sandbox-risk-badge")).toHaveTextContent(
      "R3 — Modyfikacja plików"
    );
    expect(within(prompt).getByText("Nieodwracalne")).toBeInTheDocument();

    const summary = within(prompt).getByTestId("sandbox-script-summary");
    const paragraphs = summary.querySelectorAll("p");
    expect(paragraphs).toHaveLength(2);
    expect(paragraphs[0]).toHaveTextContent("Tworzy plik raport.txt z podsumowaniem.");
    expect(paragraphs[1]).toHaveTextContent("Nadpisuje istniejący raport w katalogu roboczym.");
    expect(summary).not.toHaveTextContent("Trzecia nadmiarowa linia.");
  });

  it("toggles code preview visibility and aria-expanded via sandbox-code-toggle", () => {
    const task = makeTask();
    renderTaskTile(task);

    const toggle = screen.getByTestId("sandbox-code-toggle");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("sandbox-code-preview")).toBeInTheDocument();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByTestId("sandbox-code-preview")).not.toBeInTheDocument();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("sandbox-code-preview")).toBeInTheDocument();
  });

  it("triggers onApprove and onDeny with exact approval_id and disables buttons when busy", () => {
    const task = makeTask({
      pending_approval: makeApproval({ id: "appr-exact-42" }),
    });
    const onApprove = vi.fn();
    const onDeny = vi.fn();

    renderTaskTile(task, { onApprove, onDeny });

    fireEvent.click(screen.getByTestId("approve-button"));
    expect(onApprove).toHaveBeenCalledTimes(1);
    expect(onApprove).toHaveBeenCalledWith("appr-exact-42");

    fireEvent.click(screen.getByTestId("deny-button"));
    expect(onDeny).toHaveBeenCalledTimes(1);
    expect(onDeny).toHaveBeenCalledWith("appr-exact-42");
  });

  it("disables approve and deny buttons while decidingApproval is true", () => {
    const task = makeTask();
    renderTaskTile(task, { decidingApproval: true });

    const approveBtn = screen.getByTestId("approve-button");
    const denyBtn = screen.getByTestId("deny-button");

    expect(approveBtn).toBeDisabled();
    expect(approveBtn).toHaveTextContent("Przetwarzanie...");
    expect(denyBtn).toBeDisabled();
  });

  it("keeps standard approval prompt for non-sandbox tools without regressions", () => {
    const nonSandboxTask = makeTask({
      title: "Zapis notatki: plan.txt",
      command: "Zapisz notatkę",
      pending_approval: makeApproval({
        id: "appr-notes-99",
        tool_name: "notes.save",
        operation_summary: "Zapis notatki roboczej",
        target_resources: ["C:\\workspace_notes\\plan.txt"],
        expected_effect: "Utworzenie pliku plan.txt",
        risk_level: "R2",
        arguments: { filename: "plan.txt", content: "Treść" },
      }),
    });

    const { onApprove, onDeny } = renderTaskTile(nonSandboxTask);

    const prompt = screen.getByTestId("approval-prompt");
    expect(prompt).not.toHaveAttribute("data-approval-kind", "sandbox-script");
    expect(within(prompt).getByText(/Poziom R2/)).toBeInTheDocument();
    expect(within(prompt).getByTestId("consent-rows")).toHaveTextContent("Zapis notatki roboczej");
    expect(within(prompt).getByTestId("consent-rows")).toHaveTextContent("Narzędzie: notes.save");
    expect(screen.queryByTestId("sandbox-code-preview")).not.toBeInTheDocument();
    expect(screen.queryByTestId("sandbox-code-toggle")).not.toBeInTheDocument();

    fireEvent.click(within(prompt).getByTestId("approve-button"));
    expect(onApprove).toHaveBeenCalledWith("appr-notes-99");

    fireEvent.click(within(prompt).getByTestId("deny-button"));
    expect(onDeny).toHaveBeenCalledWith("appr-notes-99");
  });

  it("renders sandbox stdout, stderr, and truncation notice cleanly in completed TaskTile", () => {
    const completedSandboxTask = makeTask({
      status: "completed",
      pending_approval: null,
      current_step_index: null,
      current_step: null,
      progress: { completed_steps: 1, total_steps: 1 },
      completed_at: "2026-12-06T22:51:00Z",
      result: {
        summary: "Skrypt sandbox zakończony (kod 0).",
        stdout: "Znaleziono 3 plików CSV\nSuma wierszy: 42",
        stderr: "Warning: pominięto pusty wiersz w data.csv",
        truncated: true,
      },
    });

    renderTaskTile(completedSandboxTask);

    expect(screen.getByTestId("task-result-summary")).toHaveTextContent(
      "Skrypt sandbox zakończony (kod 0)."
    );
    expect(screen.getByTestId("task-result-preview")).toHaveTextContent(
      "Znaleziono 3 plików CSV"
    );
    expect(screen.getByTestId("task-result-stderr")).toHaveTextContent(
      "Warning: pominięto pusty wiersz w data.csv"
    );
    expect(
      screen.getByText(/Wyjście skryptu zostało przycięte do limitu bufora sandboxa/)
    ).toBeInTheDocument();
  });
});
