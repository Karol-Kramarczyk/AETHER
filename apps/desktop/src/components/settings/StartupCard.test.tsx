import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AetherTransport } from "../../services/apiClient";
import { getLanguage, setLanguage } from "../../services/i18n";
import type { AutostartStatus } from "../../types/system";
import { LanguageCard, StartupCard } from "./StartupCard";

const CLEAN: AutostartStatus = { enabled: false, command: null, disabled_in_task_manager: false, stale: [], blocked_reason: null };
const transport = (methods: Partial<AetherTransport>) => methods as AetherTransport;

afterEach(async () => {
  cleanup();
  await setLanguage("pl");
});

describe("StartupCard", () => {
  it("shows the real state instead of the saved one and explains a development build", async () => {
    const api = transport({ getAutostart: vi.fn().mockResolvedValue({ ...CLEAN, blocked_reason: "Wersja deweloperska." }) });
    render(<StartupCard transport={api} saved={true} disabled={false} />);
    expect(await screen.findByTestId("autostart-blocked")).toHaveTextContent("Wersja deweloperska.");
    expect(screen.getByTestId("desktop-autostart-toggle")).toHaveAttribute("aria-checked", "false");
    expect(screen.getByTestId("desktop-autostart-toggle")).toBeDisabled();
    expect(screen.queryByTestId("autostart-repair-btn")).not.toBeInTheDocument();
  });

  it("removes old entries only after the R2 confirmation", async () => {
    const stale = [{ name: "JARVIS_AI", command: "C:\\old\\jarvis.exe", problem: "Pozostałość po poprzedniej wersji programu." }];
    const repairAutostart = vi.fn().mockResolvedValue({ ...CLEAN, removed: ["JARVIS_AI"] });
    render(
      <StartupCard
        transport={transport({ getAutostart: vi.fn().mockResolvedValue({ ...CLEAN, stale }), repairAutostart })}
        saved={false}
        disabled={false}
      />
    );
    fireEvent.click(await screen.findByTestId("autostart-repair-btn"));
    expect(repairAutostart).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("autostart-repair-confirm"));
    expect(await screen.findByTestId("autostart-notice")).toHaveTextContent("JARVIS_AI");
    expect(screen.queryByTestId("autostart-stale")).not.toBeInTheDocument();
  });

  it("reads the state again after a change", async () => {
    const getAutostart = vi.fn().mockResolvedValueOnce(CLEAN).mockResolvedValue({ ...CLEAN, enabled: true, command: "aether.exe --background" });
    const onChange = vi.fn();
    render(<StartupCard transport={transport({ getAutostart })} saved={false} disabled={false} onChange={onChange} />);
    await screen.findByTestId("autostart-status");
    fireEvent.click(screen.getByTestId("desktop-autostart-toggle"));
    expect(onChange).toHaveBeenCalledWith(true);
    await waitFor(() => expect(screen.getByTestId("desktop-autostart-toggle")).toHaveAttribute("aria-checked", "true"));
  });
});

describe("LanguageCard", () => {
  it("saves the choice in the backend and translates the page without web storage", async () => {
    const save = vi.fn().mockResolvedValue({ choice: "en", language: "en", source: "user" });
    render(
      <LanguageCard
        transport={transport({
          getLanguage: vi.fn().mockResolvedValue({ choice: "auto", language: "pl", source: "system" }),
          setLanguage: save,
        })}
      />
    );
    const select = await screen.findByTestId("language-select");
    await waitFor(() => expect(select).toBeEnabled());
    expect(screen.getByText("Zgodny z językiem Windows.")).toBeInTheDocument();
    fireEvent.change(select, { target: { value: "en" } });
    await waitFor(() => expect(screen.getByRole("heading")).toHaveTextContent("Language"));
    expect(save).toHaveBeenCalledWith("en");
    expect(getLanguage()).toBe("en");
    expect(document.documentElement.lang).toBe("en");
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });
});
