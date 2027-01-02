import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { OrbState, TaskRecord } from "../types/system";
import { ClipboardQuickActionsBar } from "./ClipboardQuickActionsBar";
import { FloatingGlassOrb } from "./FloatingGlassOrb";

const SAMPLE_WAITING_TASK: TaskRecord = {
  id: "task-float-1",
  session_id: "sess-1",
  command: "Zapisz plik raport.txt",
  title: "Zapis pliku raport.txt",
  task_type: "files_write",
  status: "waiting_for_approval",
  current_step_index: 0,
  current_step: {
    id: "step-1",
    task_id: "task-float-1",
    step_index: 0,
    title: "Zapis pliku raport.txt",
    description: "Zapis R2",
    action_type: "tool_invocation",
    tool_name: "files.write",
    status: "waiting_for_approval",
    result: null,
    error: null,
    started_at: "2026-12-29T12:00:00Z",
    completed_at: null,
  },
  steps: [],
  progress: { completed_steps: 0, total_steps: 1 },
  pending_approval: {
    id: "appr-float-1",
    task_id: "task-float-1",
    step_id: "step-1",
    tool_name: "files.write",
    operation_summary: "Zapis pliku raport.txt",
    target_resources: ["raport.txt"],
    expected_effect: "Utworzenie pliku raport.txt",
    risk_level: "R2",
    reversible: true,
    sends_data_externally: false,
    arguments: { path: "raport.txt", content: "ok" },
    status: "pending",
    decision_reason: null,
    created_at: "2026-12-29T12:00:00Z",
    decided_at: null,
    consumed_at: null,
  },
  created_at: "2026-12-29T12:00:00Z",
  started_at: "2026-12-29T12:00:00Z",
  completed_at: null,
  result: null,
  error: null,
};

describe("FloatingGlassOrb & ClipboardQuickActionsBar", () => {
  it("renders all 8 Floating Orb glass states cleanly", () => {
    const states: OrbState[] = [
      "sleeping",
      "idle",
      "listening",
      "thinking",
      "executing",
      "speaking",
      "awaiting_approval",
      "error",
    ];
    const { rerender } = render(
      <FloatingGlassOrb
        state="sleeping"
        label="Uśpiony"
        currentTask={null}
        onSubmitCommand={vi.fn()}
        onExpandFullPanel={vi.fn()}
        onTriggerKillSwitch={vi.fn()}
      />
    );

    for (const st of states) {
      rerender(
        <FloatingGlassOrb
          state={st}
          label={`Stan: ${st}`}
          currentTask={null}
          onSubmitCommand={vi.fn()}
          onExpandFullPanel={vi.fn()}
          onTriggerKillSwitch={vi.fn()}
        />
      );
      expect(screen.getByTestId("floating-glass-orb-container")).toHaveAttribute(
        "data-orb-state",
        st
      );
      expect(screen.getByTestId("floating-orb-state-code")).toBeInTheDocument();
    }
  });

  it("opens the bar on single click and the consent from its micro-pill, submits command, forwards R2 approval, expands on double click, and triggers Kill-Switch", async () => {
    const onSubmit = vi.fn();
    const onExpand = vi.fn();
    const onKill = vi.fn();
    const onApprove = vi.fn();
    const onDeny = vi.fn();

    render(
      <FloatingGlassOrb
        state="awaiting_approval"
        label="Oczekiwanie na zgodę"
        currentTask={SAMPLE_WAITING_TASK}
        onSubmitCommand={onSubmit}
        onExpandFullPanel={onExpand}
        onTriggerKillSwitch={onKill}
        onApprove={onApprove}
        onDeny={onDeny}
      />
    );

    const orb = screen.getByTestId("floating-glass-orb");
    expect(screen.queryByTestId("floating-orb-popover")).not.toBeInTheDocument();

    // Pointer down + up without drag -> the bar; the micro-pill leads to the consent
    fireEvent.pointerDown(orb, { pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerUp(orb, { pointerId: 1, clientX: 100, clientY: 100 });
    await screen.findByTestId("quick-command-bar");
    expect(screen.getByTestId("micro-pill")).toHaveTextContent("Zgoda R2: Zapis pliku raport.txt");
    expect(screen.queryByRole("button", { name: "Zatwierdź" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Otwórz" }));
    expect(screen.getByTestId("floating-orb-task-summary")).toHaveTextContent(
      "Zapis pliku raport.txt"
    );
    fireEvent.click(screen.getByTestId("orb-consent-details-toggle"));
    expect(screen.getByTestId("orb-consent-details")).toHaveTextContent("Narzędzie: files.write");

    // Submit command inside popover
    const input = screen.getByTestId("quick-command-input");
    fireEvent.change(input, { target: { value: "Sprawdź stan backendu" } });
    fireEvent.submit(input.closest("form")!);
    expect(onSubmit).toHaveBeenCalledWith("Sprawdź stan backendu");

    // Approve button inside popover
    fireEvent.click(screen.getByRole("button", { name: "Zatwierdź" }));
    expect(onApprove).toHaveBeenCalledWith("appr-float-1");

    // Kill-Switch button
    fireEvent.click(screen.getByTestId("floating-kill-switch-btn"));
    expect(onKill).toHaveBeenCalledTimes(1);

    // Double click expands to full panel
    fireEvent.doubleClick(orb);
    expect(onExpand).toHaveBeenCalledTimes(1);
  });

  it("renders ClipboardQuickActionsBar and invokes action ONLY when user explicitly clicks a button", () => {
    const onRunAction = vi.fn();
    const onDismiss = vi.fn();

    render(
      <ClipboardQuickActionsBar
        preview="Przykładowy skopiowany akapit..."
        charCount={32}
        busyAction={null}
        errorMessage={null}
        onRunAction={onRunAction}
        onDismiss={onDismiss}
      />
    );

    // Zero calls before user click!
    expect(onRunAction).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("clipboard-action-fix"));
    expect(onRunAction).toHaveBeenCalledWith("fix");

    fireEvent.click(screen.getByTestId("clipboard-action-shorten"));
    expect(onRunAction).toHaveBeenCalledWith("shorten");

    fireEvent.click(screen.getByTestId("clipboard-action-translate"));
    expect(onRunAction).toHaveBeenCalledWith("translate");

    fireEvent.click(screen.getByTestId("clipboard-action-explain"));
    expect(onRunAction).toHaveBeenCalledWith("explain");

    fireEvent.click(screen.getByTestId("clipboard-quick-actions-dismiss"));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
