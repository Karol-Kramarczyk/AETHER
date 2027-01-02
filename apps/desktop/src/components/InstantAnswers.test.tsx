import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { QuickCommandBar } from "./QuickCommandBar";

describe("calculator in the bar by the Orb", () => {
  const setup = (disabled = false) => {
    const onSubmit = vi.fn();
    const onCopyAnswer = vi.fn();
    render(<QuickCommandBar history={[]} actions={[]} onSubmit={onSubmit} onCopyAnswer={onCopyAnswer} disabled={disabled} />);
    const field = screen.getByTestId<HTMLInputElement>("quick-command-input");
    const type = (value: string) => fireEvent.change(field, { target: { value } });
    return { onSubmit, onCopyAnswer, field, type };
  };

  it("copies the first result with Enter, also while AETHER is busy, and sends nothing", () => {
    const { onSubmit, onCopyAnswer, field, type } = setup(true);
    type("15% of 240");
    expect(screen.getByTestId("instant-answers")).toHaveTextContent("36");
    fireEvent.submit(field.form!);
    expect(onCopyAnswer).toHaveBeenCalledWith("36");
    expect(onSubmit).not.toHaveBeenCalled();
    expect(field.value).toBe("");
    expect(screen.queryByTestId("instant-answers")).not.toBeInTheDocument();
  });

  it("copies the clicked notation of a color, shown with a swatch", () => {
    const { onCopyAnswer, type } = setup();
    type("rgb(146, 117, 232)");
    expect(screen.getAllByTestId("color-swatch")[0]).toHaveStyle({ backgroundColor: "#9275e8" });
    fireEvent.click(screen.getByText(/^#9275e8$/i));
    expect(onCopyAnswer).toHaveBeenCalledWith(expect.stringMatching(/^#9275e8$/i));
  });

  it("still sends ordinary text", () => {
    const { onSubmit, onCopyAnswer, field, type } = setup();
    type("co mam dziś w planie na 15.00?");
    expect(screen.queryByTestId("instant-answers")).not.toBeInTheDocument();
    fireEvent.submit(field.form!);
    expect(onSubmit).toHaveBeenCalledWith("co mam dziś w planie na 15.00?");
    expect(onCopyAnswer).not.toHaveBeenCalled();
  });
});
