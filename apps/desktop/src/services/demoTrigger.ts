import { getLanguage } from "./i18n";

export type DemoMode = "full" | "fast" | "interactive";
export interface DemoRequest {
  /** What the conversation shows: the command without the trigger. */
  command: string;
  mode: DemoMode;
}

// A word of its own, so paths and addresses such as "C:/demo" or "example.com/demo" never match.
const TOKEN = /(^|\s)\/(?:demo|showcase)(?=$|[\s.,;!?])/i;
const FLAG = /(^|\s)--(interactive|fast)(?=$|[\s.,;!?])/gi;

export const DEFAULT_COMMANDS = {
  pl: "Sprawdź komputer i projekt, przetestuj zabezpieczenia i przygotuj mnie do pracy.",
  en: "Check my computer and the project, test the safeguards and get me ready to work.",
} as const;

export function withoutTrigger(text: string): string {
  return text
    .replace(TOKEN, "$1")
    .replace(FLAG, "$1")
    .replace(/[ \t]{2,}/g, " ")
    .replace(/[ \t]+([.,;!?])/g, "$1")
    .replace(/[ \t]+$/gm, "")
    .trim();
}

/** `null` when the text is an ordinary command. */
export function parseDemoTrigger(text: string): DemoRequest | null {
  if (!TOKEN.test(text)) {
    return null;
  }
  const flags = [...text.matchAll(FLAG)].map((match) => match[2].toLowerCase());
  return demoRequest(text, flags.includes("interactive") ? "interactive" : flags.includes("fast") ? "fast" : "full");
}

export function demoRequest(text: string, mode: DemoMode): DemoRequest {
  const command = withoutTrigger(text);
  return { command: /[\p{L}\p{N}]/u.test(command) ? command : DEFAULT_COMMANDS[getLanguage()], mode };
}
