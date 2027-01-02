import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App, { ORB_SLEEP_IDLE_MS } from "./App";
import { AppHeader } from "./components/AppHeader";
import { ColorPickerPanel } from "./components/ColorPickerPanel";
import { FileDropZone } from "./components/FileDropZone";
import { FloatingGlassOrb } from "./components/FloatingGlassOrb";
import HelpSheet from "./components/HelpSheet";
import { OrbLiveCaption } from "./components/OrbLiveCaption";
import { GeneralTab } from "./components/settings/GeneralTab";
import { ENABLE_AETHER_SPACE } from "./config/features";
import type { AetherTransport } from "./services/apiClient";
import type { DesktopSettings, TaskRecord } from "./types/system";

const LONG_SCOPE_TASK: TaskRecord = {
  id: "task-r2-long",
  session_id: "sess-1",
  command: "/ask-docs Podsumuj raporty",
  title: "Pytanie do Twoich plików (/ask-docs)",
  task_type: "documents_ask",
  status: "waiting_for_approval",
  current_step_index: 0,
  current_step: {
    id: "step-1",
    task_id: "task-r2-long",
    step_index: 0,
    title: "Pytanie do Twoich plików (/ask-docs)",
    description: "Wysłanie 12 fragmentów do Google Gemini.",
    action_type: "tool_invocation",
    tool_name: "documents.ask",
    status: "waiting_for_approval",
    result: null,
    error: null,
    started_at: "2026-12-31T12:00:00Z",
    completed_at: null,
  },
  steps: [],
  progress: { completed_steps: 0, total_steps: 1 },
  pending_approval: {
    id: "appr-long-1",
    task_id: "task-r2-long",
    step_id: "step-1",
    tool_name: "documents.ask",
    operation_summary: "Wysłanie pytania i 12 fragmentów (6941 znaków) do Google Gemini.",
    target_resources: Array.from({ length: 18 }, (_, i) => `C:\\Docs\\raport_${i + 1}.pdf:10-40`),
    expected_effect: "Odpowiedź z cytowaniami",
    risk_level: "R2",
    reversible: true,
    sends_data_externally: true,
    arguments: {},
    status: "pending",
    decision_reason: null,
    created_at: "2026-12-31T12:00:00Z",
    decided_at: null,
    consumed_at: null,
  },
  created_at: "2026-12-31T12:00:00Z",
  started_at: "2026-12-31T12:00:00Z",
  completed_at: null,
  result: null,
  error: null,
};

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("13 UX & Ergonomics Fixes (Frontend)", () => {
  it("enforces strict 10-minute (600 000 ms) Z4 sleep threshold and never forces sleep from standby alone", () => {
    expect(ORB_SLEEP_IDLE_MS).toBe(600_000);
    const { rerender } = render(
      <FloatingGlassOrb
        state="idle"
        label="Gotowy"
        currentTask={null}
        standby
        sleepy={false}
        onSubmitCommand={vi.fn()}
        onExpandFullPanel={vi.fn()}
        onTriggerKillSwitch={vi.fn()}
      />
    );
    expect(screen.getByTestId("orb-geometry")).toHaveAttribute("data-orb-visual-state", "idle");
    expect(screen.getByTestId("orb-eyes")).toHaveAttribute("data-mood", "calm");
    rerender(
      <FloatingGlassOrb
        state="idle"
        label="Uśpiony"
        currentTask={null}
        standby
        sleepy
        onSubmitCommand={vi.fn()}
        onExpandFullPanel={vi.fn()}
        onTriggerKillSwitch={vi.fn()}
      />
    );
    expect(screen.getByTestId("orb-geometry")).toHaveAttribute("data-orb-visual-state", "sleep");
    expect(screen.getByTestId("orb-eyes")).toHaveAttribute("data-mood", "rest");
  });

  it("keeps Floating Orb commands in Floating Orb without yanking open the full window, and offers manual Otwórz", () => {
    const onSubmit = vi.fn();
    const onExpand = vi.fn();
    const { rerender } = render(
      <FloatingGlassOrb
        state="idle"
        label="Gotowy"
        currentTask={null}
        replyText={null}
        commandBarSignal={1}
        onSubmitCommand={onSubmit}
        onExpandFullPanel={onExpand}
        onTriggerKillSwitch={vi.fn()}
      />
    );
    const input = screen.getByTestId("quick-command-input");
    fireEvent.change(input, { target: { value: "/decide React | Vue" } });
    fireEvent.submit(input.closest("form")!);
    expect(onSubmit).toHaveBeenCalledWith("/decide React | Vue");
    expect(onExpand).not.toHaveBeenCalled();

    fireEvent.contextMenu(screen.getByTestId("floating-glass-orb"));
    fireEvent.click(screen.getByRole("menuitem", { name: /Pytanie do plików/ }));
    expect(screen.getByTestId("orb-ask-docs-panel")).toBeInTheDocument();
    expect(onExpand).not.toHaveBeenCalled();

    // Close ask-docs, open details with reply in Orb, then click manual Otwórz
    fireEvent.keyDown(window, { key: "Escape" });
    rerender(
      <FloatingGlassOrb
        state="idle"
        label="Gotowy"
        currentTask={null}
        replyText="To jest szczegółowa odpowiedź z pływającego Orba."
        panelRequest={{ panel: "details", seq: 1 }}
        onSubmitCommand={onSubmit}
        onExpandFullPanel={onExpand}
        onTriggerKillSwitch={vi.fn()}
      />
    );
    expect(screen.getByText("To jest szczegółowa odpowiedź z pływającego Orba.")).toBeInTheDocument();
    expect(onExpand).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Otwórz" }));
    expect(onExpand).toHaveBeenCalledTimes(1);
  });

  it("renders compact R2/R3 consent card at Floating Orb with collapsible scope and pinned Approve/Deny buttons", () => {
    const onApprove = vi.fn();
    const onDeny = vi.fn();
    render(
      <FloatingGlassOrb
        state="awaiting_approval"
        label="Oczekiwanie na zgodę"
        currentTask={LONG_SCOPE_TASK}
        onSubmitCommand={vi.fn()}
        onExpandFullPanel={vi.fn()}
        onTriggerKillSwitch={vi.fn()}
        onApprove={onApprove}
        onDeny={onDeny}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Otwórz" }));
    expect(screen.getByTestId("orb-consent-card")).toBeInTheDocument();
    expect(screen.getByTestId("orb-consent-footer")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Zatwierdź" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Odrzuć" })).toBeVisible();
    expect(screen.queryByTestId("orb-consent-details")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("orb-consent-details-toggle"));
    expect(screen.getByTestId("orb-consent-details")).toBeInTheDocument();
    expect(screen.getByTestId("orb-consent-details")).toHaveClass("max-h-24");

    fireEvent.click(screen.getByRole("button", { name: "Zatwierdź" }));
    expect(onApprove).toHaveBeenCalledWith("appr-long-1");
  });

  it("exposes unified Orb context menu with /ask-docs and /pick and hides AetherSpace", () => {
    expect(ENABLE_AETHER_SPACE).toBe(false);
    const onPickScreen = vi.fn();
    render(
      <FloatingGlassOrb
        state="idle"
        label="Gotowy"
        currentTask={null}
        onSubmitCommand={vi.fn()}
        onExpandFullPanel={vi.fn()}
        onTriggerKillSwitch={vi.fn()}
        onPickScreen={onPickScreen}
      />
    );
    fireEvent.contextMenu(screen.getByTestId("floating-glass-orb"));
    const menu = screen.getByTestId("floating-orb-menu");
    expect(menu).toHaveTextContent("Pytanie do plików");
    expect(menu).toHaveTextContent("Color Picker");
    expect(menu).toHaveTextContent("Offline OCR");
    expect(menu).toHaveTextContent("HUD zasobów");
    expect(menu).toHaveTextContent("Sklep .aext");
    expect(menu).not.toHaveTextContent("AetherSpace");
    fireEvent.click(screen.getByRole("menuitem", { name: /Color Picker/ }));
    expect(onPickScreen).toHaveBeenCalledTimes(1);
  });

  it("defaults global command bar shortcut to Alt+P and offers Live Orb Captions toggle in Settings", () => {
    const onUpdateDesktop = vi.fn();
    const desktop: DesktopSettings = {
      autostart_enabled: false,
      floating_orb_always_on_top: true,
      clipboard_quick_actions_enabled: false,
      minimize_to_tray: true,
      command_bar_shortcut: "Alt+P",
      orb_live_captions_enabled: true,
    };
    render(<GeneralTab settings={desktop} busy={false} onUpdate={onUpdateDesktop} />);
    const select = screen.getByTestId<HTMLSelectElement>("command-bar-shortcut-select");
    expect(select.value).toBe("Alt+P");
    expect(Array.from(select.options).map((o) => o.value)).not.toContain("Ctrl+Alt+O");

    const toggle = screen.getByTestId("orb-live-captions-toggle");
    expect(toggle).toHaveAttribute("aria-checked", "true");
    fireEvent.click(toggle);
    expect(onUpdateDesktop).toHaveBeenCalledWith({ orb_live_captions_enabled: false });
  });

  it("displays OrbLiveCaption during speaking and fades out cleanly after speech ends", () => {
    vi.useFakeTimers();
    const onVisibleChange = vi.fn();
    const { rerender } = render(
      <OrbLiveCaption enabled speaking text="Uruchomiono Kalkulator." onVisibleChange={onVisibleChange} />
    );
    expect(screen.getByTestId("orb-live-caption")).toHaveTextContent("Uruchomiono Kalkulator.");
    expect(onVisibleChange).toHaveBeenLastCalledWith(true);

    rerender(<OrbLiveCaption enabled speaking={false} text="" onVisibleChange={onVisibleChange} />);
    act(() => void vi.advanceTimersByTime(500));
    expect(screen.queryByTestId("orb-live-caption")).not.toBeInTheDocument();
    expect(onVisibleChange).toHaveBeenLastCalledWith(false);
  });

  it("handles dropping a folder (Downloads / Pobrane) with contextual actions instead of unsupported file error", () => {
    const onDropFolder = vi.fn();
    render(<FileDropZone onFile={vi.fn()} onFolder={onDropFolder} />);
    const folderLike = new File([], "Downloads", { type: "" });
    fireEvent.drop(window, {
      dataTransfer: {
        types: ["Files"],
        files: [folderLike],
        items: [{ webkitGetAsEntry: () => ({ isDirectory: true, name: "Downloads" }) }],
      },
    });
    expect(screen.getByTestId("folder-drop-dialog")).toBeInTheDocument();
    expect(screen.queryByText(/Nieobsługiwany typ pliku/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Największe pliki" }));
    expect(onDropFolder).toHaveBeenCalledWith("Downloads", "largest");
  });

  it("triggers real screen capture in ColorPickerPanel (/pick) without a synthetic demo board", async () => {
    const pickScreenImage = vi.fn().mockResolvedValue({
      cancelled: false,
      width: 200,
      height: 100,
      image_base64: "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
    });
    render(
      <ColorPickerPanel
        transport={{ pickScreenImage } as unknown as AetherTransport}
        onClose={vi.fn()}
      />
    );
    await waitFor(() => expect(pickScreenImage).toHaveBeenCalledTimes(1));
    expect(screen.queryByText("#9275E8")).not.toBeInTheDocument();
  });

  it("hides AetherSpace in AppHeader and HelpSheet and shows Alt+P in HelpSheet", () => {
    render(
      <>
        <AppHeader
          view="assistant"
          dnd={null}
          eyesEnabled
          onNavigate={vi.fn()}
          onOpenPalette={vi.fn()}
          onFloatingOrb={vi.fn()}
        />
        <HelpSheet onClose={vi.fn()} />
      </>
    );
    expect(screen.queryByRole("button", { name: "AetherSpace" })).not.toBeInTheDocument();
    expect(screen.getByTestId("help-sheet")).toHaveTextContent("Alt+P");
    expect(screen.getByTestId("help-sheet")).not.toHaveTextContent("/space");
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it("keeps App exported symbol and zero storage invariant intact", () => {
    expect(App).toBeDefined();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });
});
