import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import shared from "../../../../../scripts/extension_sources/_shared/ultra.js?raw";
import page from "../../../../../scripts/extension_sources/page-watcher/ui/index.html?raw";
import type { AetherTransport } from "../../services/apiClient";
import type { PageWatcherAlert } from "../../types/system";
import { CommandPalette } from "../CommandPalette";
import { FloatingGlassOrb } from "../FloatingGlassOrb";
import { PageWatcherAlertCard, PageWatcherWatch } from "./PageWatcherAlert";
import { SandboxHtmlHost } from "./SandboxHtmlHost";

const SAMPLE_RULE = {
  id: 1,
  url: "https://shop.example/products/keyboard?variant=54996857389398",
  name: "Klawiatura Pro",
  mode: "auto",
  match_text: "",
  max_price: null,
  interval_minutes: 5,
  tts_phrase: "Klawiatura dostępna!",
  enabled: 1,
  status: "out_of_stock",
  detected_title: "Klawiatura Pro",
  detected_variant: "Obsidian Violet",
  detected_price: "549.00 PLN",
  last_checked_at: 1_790_000_000,
  last_error: null,
};

const SAMPLE_STATUS = {
  watching: true,
  monitoring_enabled: true,
  config: { monitoring_enabled: true, speak_in_dnd: false, webhook_url: "https://ntfy.sh/test-aether" },
  rules: [SAMPLE_RULE],
  alert: null,
  webhook_error: null,
  voice_enabled: true,
};

const ALERT: PageWatcherAlert = {
  id: 7,
  rule_id: 1,
  title: "Klawiatura Pro",
  variant: "Obsidian Violet",
  price: "549.00 PLN",
  url: "https://shop.example/products/keyboard?variant=54996857389398",
  at: 1_790_000_000,
};

afterEach(() => {
  cleanup();
  document.body.replaceChildren();
});

async function openPage(lang: "pl" | "en", status = SAMPLE_STATUS) {
  const parsed = new DOMParser().parseFromString(page, "text/html");
  const script = [...parsed.scripts].map((n) => n.textContent).join("\n").replace("/*{{ULTRA_JS}}*/", () => shared);
  parsed.querySelectorAll("script").forEach((n) => n.remove());
  document.body.innerHTML = parsed.body.innerHTML;

  const requests: Array<Record<string, unknown>> = [];
  const listeners: Array<(event: unknown) => void> = [];
  const post = (data: object) => listeners.forEach((listener) => listener({ source: parent, data }));
  const parent = {
    postMessage: (message: { type: string; payload?: { args: { request: Record<string, unknown> } }; requestId?: number }) => {
      if (message.type !== "aether:ext:host_action") return;
      const { request } = message.payload!.args;
      requests.push(request);
      const extra = request.op === "test_webhook" ? { webhook_tested: true } : {};
      queueMicrotask(() =>
        post({ type: "aether:host:action_result", requestId: message.requestId, ok: true, result: { ...structuredClone(status), ...extra } })
      );
    },
  };
  const settle = () => new Promise((resolve) => setTimeout(resolve, 10));
  const TEXT = new Function("parent", "addEventListener", "setTimeout", `${script}; return TEXT;`)(
    parent,
    (_type: string, listener: (event: unknown) => void) => listeners.push(listener),
    () => 0
  ) as Record<"pl" | "en", Record<string, string>>;
  post({ type: "aether:host:init", lang, theme: "obsidian-matte", state: {} });
  await settle();
  const byId = (id: string) => document.getElementById(id) as HTMLInputElement;
  return { TEXT, requests, byId, settle };
}

describe("Page Watcher (.aext) panel", () => {
  it("supports complete PL/EN localization without localStorage or backdrop-filter", async () => {
    const pl = await openPage("pl");
    expect(Object.keys(pl.TEXT.en).sort()).toEqual(Object.keys(pl.TEXT.pl).sort());
    expect(document.body).toHaveTextContent("Obserwowane strony");
    expect(document.body).toHaveTextContent("Klawiatura Pro");
    expect(document.body).toHaveTextContent("Obsidian Violet");
    expect(document.body).toHaveTextContent("549.00 PLN");

    const en = await openPage("en");
    expect(document.body).toHaveTextContent("Watched pages");
    expect(document.body).toHaveTextContent("Send phone test");
    for (const value of Object.values(en.TEXT.en)) {
      expect(value).not.toMatch(/[ąćęłńóśźż]/i);
    }
    expect(page).not.toMatch(/localStorage|sessionStorage|backdrop-filter/);
  });

  it("submits new watched page and triggers phone push test", async () => {
    const { requests, byId, settle } = await openPage("pl");
    byId("url").value = "https://shop.example/products/mouse?variant=123";
    byId("name").value = "Myszka";
    byId("interval").value = "10";
    byId("tts_phrase").value = "Myszka już jest!";
    byId("add-form").dispatchEvent(new Event("submit", { cancelable: true }));
    await settle();
    expect(requests.at(-1)).toMatchObject({
      op: "add",
      url: "https://shop.example/products/mouse?variant=123",
      name: "Myszka",
      interval_minutes: 10,
      tts_phrase: "Myszka już jest!",
    });

    byId("test-webhook").click();
    await settle();
    expect(requests.at(-1)).toMatchObject({ op: "test_webhook", webhook_url: "https://ntfy.sh/test-aether" });
    expect(byId("webhook-status")).toHaveTextContent("Wysłano testowe powiadomienie na telefon.");
  });
});

describe("Page Watcher in AETHER (SandboxHtmlHost, Floating Orb alert, Ctrl+K)", () => {
  it("asks R2 consent for add/start/resume_rule/probe and keeps status/pause_rule silent", async () => {
    const runHostAction = vi.fn().mockResolvedValue({ action: "page_watcher", result: SAMPLE_STATUS, task: null });
    const previewHostAction = vi.fn().mockResolvedValue({
      action: "page_watcher",
      risk: "R2",
      steps: [{ title: "Obserwuj stronę shop.example (co 5 min)", risk: "R2" }],
    });
    const transport = { runHostAction, previewHostAction } as unknown as AetherTransport;
    render(<SandboxHtmlHost extensionId="page-watcher" name="Strażnik Stron" version="1.0.0" html="" transport={transport} />);
    const frame = screen.getByTestId<HTMLIFrameElement>("sandbox-iframe-page-watcher");
    const send = (request: object) =>
      act(async () => {
        const data = {
          type: "aether:ext:host_action",
          extensionId: "page-watcher",
          payload: { action: "page_watcher", args: { request } },
          requestId: 1,
        };
        window.dispatchEvent(new MessageEvent("message", { data, source: frame.contentWindow }));
      });

    await send({ op: "status" });
    await send({ op: "pause_rule", rule_id: 1 });
    expect(runHostAction).toHaveBeenCalledTimes(2);
    expect(previewHostAction).not.toHaveBeenCalled();

    await send({ op: "add", url: "https://shop.example/products/item" });
    await waitFor(() => expect(previewHostAction).toHaveBeenCalledTimes(1));
  });

  it("shows compact PageWatcherAlertCard beside FloatingGlassOrb without opening main window, and opens/closes on click", async () => {
    const onOpen = vi.fn();
    const onClose = vi.fn();
    const onExpand = vi.fn();
    const onOpenPageWatcher = vi.fn();
    const waitForPageWatcherAlert = vi.fn().mockResolvedValue({ watching: true, alert: ALERT });
    const onAlert = vi.fn();

    render(
      <>
        <PageWatcherWatch transport={{ waitForPageWatcherAlert } as unknown as AetherTransport} onAlert={onAlert} />
        <FloatingGlassOrb
          state="idle"
          label="Gotowy"
          currentTask={null}
          onSubmitCommand={vi.fn()}
          onExpandFullPanel={onExpand}
          onTriggerKillSwitch={vi.fn()}
          onOpenPageWatcher={onOpenPageWatcher}
          alertCard={<PageWatcherAlertCard alert={ALERT} onOpen={onOpen} onClose={onClose} />}
        />
      </>
    );

    await waitFor(() => expect(onAlert).toHaveBeenCalledWith(ALERT));
    expect(screen.getByTestId("page-watcher-alert")).toHaveTextContent("Klawiatura Pro");
    expect(screen.getByTestId("page-watcher-alert-meta")).toHaveTextContent("Obsidian Violet · 549.00 PLN");

    fireEvent.click(screen.getByTestId("page-watcher-open-btn"));
    expect(onOpen).toHaveBeenCalledTimes(1);
    expect(onExpand).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("page-watcher-close-btn"));
    expect(onClose).toHaveBeenCalledTimes(1);

    // Floating Orb menu quick-open entry
    fireEvent.contextMenu(screen.getByTestId("floating-glass-orb"));
    fireEvent.click(screen.getByTestId("orb-menu-page-watcher"));
    expect(onOpenPageWatcher).toHaveBeenCalledTimes(1);
  });

  it("lists Page Watcher in Ctrl+K CommandPalette when installed and enabled", async () => {
    const onOpenPageWatcher = vi.fn();
    const transport = {
      listPlugins: vi.fn().mockResolvedValue({ plugins: [], isolation_notice: "" }),
      getScenes: vi.fn().mockResolvedValue([]),
      listMemories: vi.fn().mockResolvedValue({ entries: [], counts: {}, matching_tasks: [] }),
    } as unknown as AetherTransport;
    render(
      <CommandPalette
        transport={transport}
        busy={false}
        onClose={vi.fn()}
        onNavigate={vi.fn()}
        onOpenSettings={vi.fn()}
        onOpenHistory={vi.fn()}
        onNewConversation={vi.fn()}
        onOpenConversation={vi.fn()}
        onSearchMemory={vi.fn()}
        onCaptureRegion={vi.fn()}
        onOpenPageWatcher={onOpenPageWatcher}
        onTask={vi.fn()}
        onSubmitCommand={vi.fn()}
      />
    );
    fireEvent.change(screen.getByTestId("palette-input"), { target: { value: "straznik stron" } });
    fireEvent.click(await screen.findByRole("option", { name: /Strażnik Stron/ }));
    expect(onOpenPageWatcher).toHaveBeenCalledTimes(1);
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });
});
