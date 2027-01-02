import { act, render } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import page from "../../../../../scripts/extension_sources/ultra-orb-forge/ui/index.html?raw";
import helpers from "../../../../../scripts/extension_sources/_shared/ultra.js?raw";
import { OrbGeometry } from "../AetherOrb";
import { ORB_VISUALS, type OrbVisualState } from "../orbVisual";

type Change = [element: number, attribute: string, idle: string | null, changed: string | null];
interface OrbModel {
  id: string;
  markup: string;
  looks: Record<OrbVisualState, Change[]>;
}
const ID = "ORB-";
const SLASH = '[data-testid="orb-mute-slash"]';

/** The real component in one look. The line of a muted Orb is in every one, but hidden, so all have the same elements. */
function drawn(look: OrbVisualState): HTMLElement {
  const box = document.createElement("div");
  // The hexagon and the eyes have ids of their own.
  const own: string[] = [];
  box.innerHTML = renderToStaticMarkup(<OrbGeometry look={look} />).replace(/_R_\w*?_/g, (id) => {
    if (!own.includes(id)) own.push(id);
    return `${ID}${own.indexOf(id)}`;
  });
  if (!box.querySelector(SLASH)) {
    const muted = drawn("muted").querySelector(SLASH)!;
    muted.setAttribute("visibility", "hidden");
    box.querySelector(".orb-rim > svg")!.append(muted);
  }
  return box.firstElementChild as HTMLElement;
}
const elements = (root: Element) => [root, ...root.querySelectorAll("*")];

function model(): OrbModel {
  const idle = drawn("idle");
  const looks = Object.fromEntries(
    ORB_VISUALS.map((look) => {
      const [before, after] = [elements(idle), elements(drawn(look))];
      expect(after.map((item) => item.tagName)).toEqual(before.map((item) => item.tagName));
      const changes = before.flatMap((item, at) =>
        [...new Set([...item.getAttributeNames(), ...after[at].getAttributeNames()])]
          .filter((name) => item.getAttribute(name) !== after[at].getAttribute(name))
          .map((name): Change => [at, name, item.getAttribute(name), after[at].getAttribute(name)])
      );
      return [look, changes];
    })
  ) as OrbModel["looks"];
  return { id: ID, markup: idle.outerHTML, looks };
}

/** Runs the page as it is packed, with this window in the place of AETHER. */
function openForge(orb: { skin: string; eyes: string }, lang = "pl") {
  document.body.innerHTML = /<body>([\s\S]*?)<script>/.exec(page)![1];
  const script = /<script>([\s\S]*)<\/script>/.exec(page)![1]
    .replace("/*{{ULTRA_JS}}*/", () => helpers)
    .replace("/*{{ORB_JSON}}*/null", () => JSON.stringify(model()));
  new Function(script)();
  const say = (data: object) => window.dispatchEvent(new MessageEvent("message", { data, source: window }));
  say({ type: "aether:host:init", lang, state: {}, orb });
}
const preview = () => document.querySelector<HTMLElement>("#preview .orb")!;
const stateButton = (state: string) => document.querySelector<HTMLButtonElement>(`#states [data-state="${state}"]`)!;

describe("Orb Forge", () => {
  afterEach(() => {
    document.body.innerHTML = "";
    vi.useRealTimers();
  });

  it("is packed with the current Orb", async () => {
    // After a change of AetherOrb.tsx: run this file with `-u`, then scripts/build_extension_catalog.py.
    await expect(JSON.stringify(model())).toMatchFileSnapshot("../../../../../scripts/extension_sources/_shared/orb.json");
  });

  it("shows the rounded hexagon, not the old sphere", () => {
    vi.useFakeTimers();
    openForge({ skin: "cryo-prism", eyes: "round" });
    expect(preview().querySelector('[data-orb-shape="hexagon"] .orb-hex-body')).not.toBeNull();
    expect(preview().dataset).toMatchObject({ orbSkin: "cryo-prism", orbEyes: "round" });
    expect(document.querySelectorAll('.orb [data-orb-shape="hexagon"]')).toHaveLength(1 + 5 + 4);
    expect(page).not.toMatch(/border-radius: 50%|radial-gradient/);
    const ids = [...document.querySelectorAll(".orb [id]")].map((item) => item.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("previews all 11 states exactly as the app draws them", () => {
    vi.useFakeTimers();
    openForge({ skin: "default", eyes: "classic" });
    const buttons = [...document.querySelectorAll<HTMLButtonElement>("#states button")];
    expect(buttons.map((item) => item.dataset.state).sort()).toEqual([...ORB_VISUALS].sort());
    const plain = (root: Element) =>
      elements(root).map((item) =>
        item.getAttributeNames().filter((name) => name !== "id").sort().map((name) => `${name}=${item.getAttribute(name)!.replace(/orb\d+-|ORB-/g, "")}`).join(" ")
      );
    // There and back, so that nothing of an earlier state stays.
    for (const state of [...ORB_VISUALS, ...[...ORB_VISUALS].reverse()]) {
      act(() => stateButton(state).click());
      expect(plain(preview().firstElementChild!), state).toEqual(plain(drawn(state)));
      expect(document.querySelectorAll('#states [aria-pressed="true"]')).toHaveLength(1);
      expect(stateButton(state)).toHaveAttribute("aria-pressed", "true");
    }
    const { container } = render(<OrbGeometry look="consent" />);
    act(() => stateButton("consent").click());
    expect(preview().querySelector(".orb-badge[data-on]")).toHaveAttribute("data-badge", "consent");
    expect(container.querySelector(".orb-badge[data-on]")).toHaveAttribute("data-badge", "consent");
  });

  it("names the states in English too", () => {
    vi.useFakeTimers();
    openForge({ skin: "default", eyes: "classic" }, "en");
    expect(stateButton("sleep")).toHaveTextContent("Sleep");
    expect(document.querySelector("#states")).toHaveAttribute("aria-label", "Preview an Orb state");
  });
});
