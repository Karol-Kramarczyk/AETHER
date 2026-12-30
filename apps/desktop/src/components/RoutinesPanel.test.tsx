import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AetherTransport } from "../services/apiClient";
import { parseSlash } from "../services/slashCommands";
import type { Routine, RoutinesResponse } from "../types/system";
import { noticePills } from "./RemindersPanel";
import { describeSchedule, RoutinesPanel } from "./RoutinesPanel";

const ROUTINE: Routine = {
  id: "r1",
  name: "Poranek",
  action: "daily_brief",
  schedule: { kind: "daily", time: "08:00", days: [] },
  speak: false,
  enabled: true,
  next_run_at: 1798614000,
  last_run_at: null,
  last_result: null,
};
const RESULT = { ok: true, title: "Twój Dzień", content: "**Timery:** brak", spoken: "Brak timerów." };
const view = (...routines: Routine[]): RoutinesResponse => ({
  routines,
  greeting: false,
  actions: [
    { id: "daily_brief", title: "Twój Dzień", plugin: null, ready: true },
    { id: "habit_reminder", title: "Przypomnienie o nawykach", plugin: "habit-streak", ready: false },
  ],
});

function setup(data: RoutinesResponse, openId?: string) {
  const methods = {
    getRoutines: vi.fn().mockResolvedValue(data),
    saveRoutine: vi.fn().mockResolvedValue(data),
    deleteRoutine: vi.fn().mockResolvedValue(view()),
    routineAction: vi.fn().mockResolvedValue(view({ ...ROUTINE, last_run_at: 1798614000, last_result: RESULT })),
    setGreeting: vi.fn().mockResolvedValue({ ...data, greeting: true }),
  };
  const onSpeak = vi.fn();
  render(<RoutinesPanel transport={methods as Partial<AetherTransport> as AetherTransport} openId={openId} onSpeak={onSpeak} />);
  return { ...methods, onSpeak };
}

describe("RoutinesPanel", () => {
  it("runs a routine now, shows the result and reads it aloud", async () => {
    const { routineAction, onSpeak, deleteRoutine } = setup(view(ROUTINE));
    fireEvent.click(await screen.findByRole("button", { name: "Uruchom teraz: Poranek" }));
    expect(await screen.findByTestId("routine-result")).toHaveTextContent("Timery: brak");
    expect(routineAction).toHaveBeenCalledWith("r1", "run-now");
    fireEvent.click(screen.getByRole("button", { name: "Przeczytaj na głos" }));
    expect(onSpeak).toHaveBeenCalledWith("Brak timerów.");
    fireEvent.click(screen.getByRole("button", { name: "Pauza: Poranek" }));
    await waitFor(() => expect(routineAction).toHaveBeenCalledWith("r1", "pause"));
    await waitFor(() => expect(screen.getByRole("button", { name: "Usuń: Poranek" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Usuń: Poranek" }));
    await waitFor(() => expect(deleteRoutine).toHaveBeenCalledWith("r1"));
    expect(await screen.findByText(/Nie masz jeszcze rutyn/)).toBeInTheDocument();
  });

  it("edits the days and says which plugin is needed", async () => {
    const { saveRoutine } = setup(view(ROUTINE));
    fireEvent.click(await screen.findByRole("button", { name: "Edytuj: Poranek" }));
    fireEvent.change(screen.getByLabelText("Kiedy"), { target: { value: "weekly" } });
    fireEvent.click(screen.getByRole("button", { name: "pt" }));
    fireEvent.change(screen.getByLabelText("Co zrobić"), { target: { value: "habit_reminder" } });
    expect(screen.getByTestId("routine-editor")).toHaveTextContent("habit-streak");
    fireEvent.click(screen.getByRole("button", { name: "Zapisz" }));
    await waitFor(() =>
      expect(saveRoutine).toHaveBeenCalledWith(
        { name: "Poranek", action: "habit_reminder", schedule: { kind: "weekly", time: "08:00", days: [0, 1, 2, 3] }, speak: false },
        "r1"
      )
    );
  });

  it("opens the result from the pill and keeps the greeting off until it is chosen", async () => {
    const { setGreeting } = setup(view({ ...ROUTINE, last_run_at: 1798614000, last_result: RESULT }), "r1");
    expect(await screen.findByTestId("routine-result")).toBeInTheDocument();
    const toggle = screen.getByRole("switch", { name: "Powitanie głosowe" });
    expect(toggle).not.toBeChecked();
    fireEvent.click(toggle);
    await waitFor(() => expect(setGreeting).toHaveBeenCalledWith(true));
  });

  it("has a compact pill and a slash command", () => {
    const dismiss = vi.fn();
    const open = vi.fn();
    const alert = { id: "routine-r1", kind: "routine", text: "Twój Dzień gotowy", at: 1 };
    const [pill] = noticePills([], [alert], vi.fn(), dismiss, open);
    expect(pill.actions?.map((action) => action.label)).toEqual(["Otwórz", "×"]);
    pill.actions![0].run();
    expect(dismiss).toHaveBeenCalledWith("routine-r1");
    expect(open).toHaveBeenCalledWith("r1");
    expect(parseSlash("/routine Poranek")).toEqual({ type: "routine", name: "Poranek" });
    expect(parseSlash("/routine")).toEqual({ type: "routine", name: "" });
    expect(describeSchedule({ kind: "weekly", time: "07:00", days: [0, 6] })).toBe("pn, nd o 07:00");
  });
});
