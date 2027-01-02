import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AetherTransport } from "../../services/apiClient";
import type { UpdateCheckResult } from "../../types/system";
import { AboutCard } from "./AboutCard";

const INSTALLER = "https://github.com/Karol-Kramarczyk/AETHER/releases/download/v1.1.0/AETHER-setup.exe";
const setup = (result: Partial<UpdateCheckResult> | Error) => {
  const methods = {
    getHealth: vi.fn().mockResolvedValue({ version: "1.0.0" }),
    checkForUpdates:
      result instanceof Error
        ? vi.fn().mockRejectedValue(result)
        : vi.fn().mockResolvedValue({ current: "1.0.0", latest: null, update_available: false, download_url: null, installer: false, ...result }),
    openUpdatePage: vi.fn().mockResolvedValue({ task: null }),
  };
  render(<AboutCard transport={methods as unknown as AetherTransport} />);
  return methods;
};

describe("AboutCard", () => {
  it("asks GitHub only after a click and offers the installer", async () => {
    const { checkForUpdates, openUpdatePage } = setup({ latest: "1.1.0", update_available: true, download_url: INSTALLER, installer: true });
    expect(await screen.findByText("1.0.0")).toBeInTheDocument();
    expect(checkForUpdates).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("check-updates-btn"));
    expect(await screen.findByTestId("latest-version")).toHaveTextContent("1.1.0");
    expect(screen.getByTestId("update-state")).toHaveTextContent("Jest nowa wersja");
    expect(screen.getByTestId("download-link")).toHaveTextContent(INSTALLER);
    fireEvent.click(screen.getByTestId("download-update-btn"));
    expect(await screen.findByRole("status")).toHaveTextContent("Otwarto w przeglądarce.");
    expect(openUpdatePage).toHaveBeenCalledWith(); // the address is never sent from here
  });

  it("says when there is nothing newer", async () => {
    setup({ latest: "1.0.0" });
    fireEvent.click(screen.getByTestId("check-updates-btn"));
    expect(await screen.findByTestId("update-state")).toHaveTextContent("Masz najnowszą wersję");
  });

  it("explains a missing release and a failed check", async () => {
    setup({});
    fireEvent.click(screen.getByTestId("check-updates-btn"));
    expect(await screen.findByTestId("latest-version")).toHaveTextContent("Nie ma jeszcze żadnego wydania");
    expect(screen.queryByTestId("download-update-btn")).not.toBeInTheDocument();
  });

  it("shows an error when GitHub does not answer", async () => {
    setup(new Error("GitHub nie odpowiada."));
    fireEvent.click(screen.getByTestId("check-updates-btn"));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByTestId("check-updates-btn")).toBeEnabled();
  });
});
