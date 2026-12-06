import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "./App";
import { ApiClientError, type AetherTransport } from "./services/apiClient";
import type { DiagnosticsResponse, StatusResponse } from "./types/system";

const MOCK_STATUS: StatusResponse = {
  status: "online",
  orb_state: "idle",
  version: "0.1.0",
  host: "127.0.0.1",
  port: 8765,
  session_id: "sess-123",
  uptime_seconds: 1.5,
  database: {
    db_path: "C:\\Users\\Test\\AppData\\Local\\AETHER\\data\\aether.db",
    exists: true,
    sqlite_version: "3.50.4",
    session_count: 1,
    event_count: 2,
  },
  recent_events: [],
};

const MOCK_DIAGNOSTICS: DiagnosticsResponse = {
  collected_at: "2026-12-06T15:00:00Z",
  platform: { system: "Windows", release: "11", machine: "AMD64" },
  readiness: { core_backend: true, local_ai: false },
  database: MOCK_STATUS.database,
  tools: [
    { name: "python", available: true, version: "3.13.17 (64bit)", path: "python.exe", details: null },
    { name: "ollama", available: false, version: null, path: null, details: "Not installed" },
  ],
};

describe("AETHER Stage 1 App", () => {
  it("transitions orb to idle and expands real diagnostics when backend responds", async () => {
    const transport: AetherTransport = {
      getHealth: vi.fn().mockResolvedValue({ status: "ok", service: "aether-backend", version: "0.1.0" }),
      getStatus: vi.fn().mockResolvedValue(MOCK_STATUS),
      getDiagnostics: vi.fn().mockResolvedValue(MOCK_DIAGNOSTICS),
    };

    const { container } = render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy (idle)");
    });
    expect(container.querySelector("[data-orb-state='idle']")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Rozwiń diagnostykę" }));
    expect(screen.getByText("3.13.17 (64bit)")).toBeInTheDocument();
    expect(screen.getByText("Brak")).toBeInTheDocument();
  });

  it("transitions orb to error and does not fake connection when backend is offline", async () => {
    const transport: AetherTransport = {
      getHealth: vi.fn().mockRejectedValue(new ApiClientError("Brak połączenia z lokalnym backendem AETHER.")),
      getStatus: vi.fn(),
      getDiagnostics: vi.fn(),
    };

    const { container } = render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Brak połączenia z backendem");
    });
    expect(container.querySelector("[data-orb-state='error']")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Brak połączenia z lokalnym backendem AETHER.");
  });
});
