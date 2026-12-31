import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { startEnglish } from "../../i18n/english";
import type { AIStatusResponse, ApprovalRequestRecord } from "../../types/system";
import { ConsentRows } from "../ConsentRows";
import { GeminiTab } from "./GeminiTab";

const status = (persona_mode?: AIStatusResponse["persona_mode"]) =>
  ({ selected_model: "gemini-2.5-pro", available_models: [], api_key_configured: true, persona_mode }) as unknown as AIStatusResponse;

function show(mode?: AIStatusResponse["persona_mode"], onUpdate = vi.fn().mockResolvedValue(undefined)) {
  render(
    <GeminiTab aiStatus={status(mode)} usage={null} updating={false} testing={false} testResult={null} onUpdate={onUpdate} />
  );
  return { onUpdate, select: screen.getByTestId<HTMLSelectElement>("persona-mode-select") };
}

const labels = (select: HTMLSelectElement) => [...select.options].map((option) => option.textContent);

let stop: (() => void) | undefined;
afterEach(() => {
  stop?.();
  stop = undefined;
});

describe("personality in settings", () => {
  it("starts with the Protocol manner and sends a change only to the backend", () => {
    const { onUpdate, select } = show();
    expect(select).toHaveValue("protocol");
    expect(labels(select)).toEqual(["Protokół (Sztywny)", "Rzeczowy", "Standardowy"]);
    fireEvent.change(select, { target: { value: "concise" } });
    expect(onUpdate).toHaveBeenCalledWith({ persona_mode: "concise" });
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("shows the mode saved in the backend, also in English", () => {
    stop = startEnglish().stop;
    const { select } = show("natural");
    expect(select).toHaveValue("natural");
    stop();
    stop = startEnglish().stop;
    expect(labels(select)).toEqual(["Protocol (Formal)", "Concise", "Natural"]);
    expect(select).toHaveAccessibleName("Personality");
  });
});

describe("scope of an operation on the consent card", () => {
  const approval = (count: number) =>
    ({
      tool_name: "files.batch_ops",
      operation_summary: "Porządki w folderze",
      expected_effect: `Przeniesienie plików do podfolderów: ${count}. Nic nie zostanie usunięte ani nadpisane.`,
      target_resources: Array.from({ length: count }, (_, at) => `plik${at}.pdf → Dokumenty`),
      reversible: true,
      sends_data_externally: false,
    }) as unknown as ApprovalRequestRecord;

  it("lists every planned move", () => {
    render(<ConsentRows approval={approval(120)} />);
    expect(screen.getByTestId("consent-targets").children).toHaveLength(120);
  });

  it("keeps a short scope in one line", () => {
    render(<ConsentRows approval={approval(2)} />);
    expect(screen.queryByTestId("consent-targets")).not.toBeInTheDocument();
    expect(screen.getByText(/plik0.pdf → Dokumenty, plik1.pdf/)).toBeInTheDocument();
  });

  it("is translated", () => {
    render(<ConsentRows approval={approval(120)} />);
    stop = startEnglish().stop;
    expect(screen.getByTestId("consent-rows")).toHaveTextContent(
      "Moving files to subfolders: 120. Nothing will be deleted or overwritten."
    );
  });
});
