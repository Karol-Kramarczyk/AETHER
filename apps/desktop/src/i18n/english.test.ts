import { afterEach, describe, expect, it } from "vitest";
import { setLanguage, t } from "../services/i18n";

const settle = () => new Promise((resolve) => setTimeout(resolve));

afterEach(async () => {
  await setLanguage("pl");
  document.body.innerHTML = "";
});

describe("English interface", () => {
  it("translates what is on the page and what comes later, and brings Polish back", async () => {
    document.body.innerHTML = `<button title="Zamknij"> Anuluj </button><p data-no-i18n>Anuluj</p><p class="select-text">Anuluj</p>`;
    const [button, own, reply] = document.body.children;
    await setLanguage("en");
    expect(button.textContent).toBe(" Cancel ");
    expect(button.getAttribute("title")).toBe("Close");
    expect([own.textContent, reply.textContent]).toEqual(["Anuluj", "Anuluj"]);

    document.body.append(Object.assign(document.createElement("p"), { textContent: "Zapisz" }));
    (button.firstChild as Text).data = "Zamknij";
    await settle();
    expect(document.body.lastElementChild!.textContent).toBe("Save");
    expect(button.textContent).toBe("Close");

    await setLanguage("pl");
    expect(button.textContent).toBe("Zamknij");
    expect(button.getAttribute("title")).toBe("Zamknij");
    expect(document.body.lastElementChild!.textContent).toBe("Zapisz");
  });

  it("fills in changing values and leaves unknown texts alone", async () => {
    expect(t("Brakuje 40 XP")).toBe("Brakuje 40 XP");
    await setLanguage("en");
    expect(t("Brakuje 40 XP")).toBe("40 XP short");
    expect(t("Anuluj. Zapisz. Jakiś nieznany tekst.")).toBe("Anuluj. Zapisz. Jakiś nieznany tekst.");
    expect(t("Brak aktywnych timerów i przypomnień. Wszystkie nawyki na dziś odhaczone.")).not.toMatch(/[ąęłś]/);
    expect(t("Zamknij → Zapisz")).toBe("Close → Save");
    expect(t("Moja notatka: wyłącz")).toBe("Moja notatka: turn off");
    expect(t("Jakiś zupełnie nieznany tekst")).toBe("Jakiś zupełnie nieznany tekst");
  });
});
