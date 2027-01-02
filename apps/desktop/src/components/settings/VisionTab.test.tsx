import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SPACE_OFF, SPACE_ON, STEERING_OFF, STEERING_ON } from "../../aetherspace/testing";
import { VisionTab } from "./VisionTab";

function renderTab(props: Partial<Parameters<typeof VisionTab>[0]> = {}) {
  const handlers = {
    onUpdateSpace: vi.fn(),
    onUpdateSteering: vi.fn(),
    onToggleSteering: vi.fn(),
    onOpenSpace: vi.fn(),
  };
  render(
    <VisionTab
      visionStatus={null}
      space={SPACE_OFF}
      steering={STEERING_OFF}
      updating={false}
      enableAetherSpace
      {...handlers}
      {...props}
    />
  );
  return handlers;
}

describe("VisionTab", () => {
  it("shows Screen Vision, AetherSpace and Hand Steering separately, with the camera off", () => {
    const handlers = renderTab();
    expect(screen.getByTestId("vision-settings-card")).toHaveTextContent("Screen Vision");
    expect(screen.getByTestId("aetherspace-settings-card")).toHaveTextContent("AetherSpace");
    expect(screen.getByTestId("hand-steering-status-badge")).toHaveTextContent("Wyłączone");
    expect(screen.getByTestId("hand-steering-settings-card")).toHaveTextContent("bez podglądu kamery");
    expect(handlers.onToggleSteering).not.toHaveBeenCalled();
  });

  it("opening AetherSpace does not touch steering, and each card saves its own settings", () => {
    const handlers = renderTab();
    fireEvent.click(screen.getByTestId("open-aetherspace-btn"));
    expect(handlers.onOpenSpace).toHaveBeenCalledTimes(1);
    expect(handlers.onToggleSteering).not.toHaveBeenCalled();

    fireEvent.change(screen.getByTestId("aetherspace-size-select"), { target: { value: "1280x720" } });
    expect(handlers.onUpdateSpace).toHaveBeenCalledWith({ preview_size: "1280x720" });
    fireEvent.change(screen.getByTestId("steering-binding-thumbs_up"), { target: { value: "show_orb" } });
    expect(handlers.onUpdateSteering).toHaveBeenCalledWith({ bindings: { thumbs_up: "show_orb" } });
  });

  it("offers no gesture action that clicks or approves", () => {
    renderTab();
    const options = within(screen.getByTestId("steering-binding-pinch")).getAllByRole("option");
    expect(options.map((option) => option.textContent).join(" ")).not.toMatch(/zatwierdź|kliknij/i);
  });

  it("tells which mode lost the camera", () => {
    const notice = "Wyłączono AetherSpace — kamerę przejął Hand Steering.";
    renderTab({ steering: { ...STEERING_ON, notice } });
    expect(screen.getByRole("status")).toHaveTextContent(notice);
    expect(screen.getByTestId("hand-steering-status-badge")).toHaveTextContent("Kamera włączona");
  });

  it("does not present AetherSpace as steering", () => {
    renderTab({ space: SPACE_ON });
    expect(screen.getByTestId("hand-steering-status-badge")).toHaveTextContent("Wyłączone");
  });

  it("hides AetherSpace settings card by default when ENABLE_AETHER_SPACE is false", () => {
    renderTab({ enableAetherSpace: undefined });
    expect(screen.queryByTestId("aetherspace-settings-card")).not.toBeInTheDocument();
    expect(screen.getByTestId("hand-steering-settings-card")).toBeInTheDocument();
  });
});
