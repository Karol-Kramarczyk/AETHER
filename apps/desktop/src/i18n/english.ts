import dictionary from "./en.json";

/** What people and the AI wrote, and code: shown exactly as it is. */
const UNTOUCHED = "[data-no-i18n], .select-text, .whitespace-pre-wrap, textarea, pre, code, kbd, script, style";
const ATTRIBUTES = ["title", "aria-label", "placeholder", "alt", "data-tip"] as const;
const CACHE_LIMIT = 4000;

interface Pattern {
  match: RegExp;
  english: string;
  order: number[];
}

const exact = new Map<string, string>();
const patterns: Pattern[] = [];
for (const [polish, english] of Object.entries(dictionary as Record<string, string>)) {
  if (!/\{\d\}/.test(polish)) {
    exact.set(polish, english);
    continue;
  }
  const order: number[] = [];
  const source = polish
    .split(/(\{\d\})/)
    .map((part) => {
      if (/^\{\d\}$/.test(part)) {
        order.push(Number(part[1]));
        return "([\\s\\S]*?)";
      }
      return part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    })
    .join("");
  patterns.push({ match: new RegExp(`^${source}$`), english, order });
}
// The one with the most fixed text goes first, so a general sentence never wins over an exact one.
patterns.sort((a, b) => b.match.source.length - a.match.source.length);

const cache = new Map<string, string>();

function lookUp(text: string): string {
  const known = exact.get(text) ?? cache.get(text);
  if (known !== undefined) {
    return known;
  }
  let result = text;
  for (const { match, english, order } of patterns) {
    const found = match.exec(text);
    if (found) {
      const values: string[] = [];
      order.forEach((index, at) => (values[index] = translate(found[at + 1])));
      result = english.replace(/\{(\d)\}/g, (_all, index) => values[Number(index)] ?? "");
      break;
    }
  }
  if (result === text) {
    // Joined texts are looked up part by part: notes with dots, chains of steps, "state — detail", sentences of a report.
    const joint = [" · ", " → ", " — "].find((mark) => text.includes(mark));
    const sentences = text.split(/(?<=[.!?…])\s+(?=\p{Lu})/u);
    if (joint) {
      const at = text.indexOf(joint);
      result = lookUp(text.slice(0, at)) + joint + lookUp(text.slice(at + joint.length));
    } else if (sentences.length > 1) {
      result = sentences.map(lookUp).join(" ");
    } else {
      // "Name: action" and headings with a colon.
      const [label, rest] = text.endsWith(":") ? [text.slice(0, -1), ""] : text.split(/: (.+)/s);
      if (rest !== undefined) {
        result = `${lookUp(label)}:${rest && ` ${lookUp(rest)}`}`;
      }
    }
  }
  if (cache.size >= CACHE_LIMIT) {
    cache.clear();
  }
  cache.set(text, result);
  return result;
}

/** The English text, or the same text when it is not in the dictionary. Spaces around it are kept. */
export function translate(text: string): string {
  const trimmed = text.replace(/\s+/g, " ").trim();
  if (trimmed.length < 2 || !/\p{L}/u.test(trimmed)) {
    return text;
  }
  const english = lookUp(trimmed);
  return english === trimmed ? text : `${/^\s*/.exec(text)![0]}${english}${/\s*$/.exec(text)![0]}`;
}

/** Translates the document and everything React puts in it later; `stop` brings the Polish texts back. */
export function startEnglish(): { translate: (text: string) => string; stop: () => void } {
  const texts = new WeakMap<Text, { polish: string; english: string }>();
  const attributes = new WeakMap<Element, Map<string, { polish: string; english: string }>>();

  const doText = (node: Text) => {
    const now = node.data;
    if (texts.get(node)?.english === now || node.parentElement?.closest(UNTOUCHED)) {
      return;
    }
    const english = translate(now);
    if (english !== now) {
      texts.set(node, { polish: now, english });
      node.data = english;
    }
  };
  const doAttribute = (element: Element, name: string) => {
    const now = element.getAttribute(name);
    const saved = attributes.get(element);
    if (now === null || saved?.get(name)?.english === now || element.closest("[data-no-i18n]")) {
      return;
    }
    const english = translate(now);
    if (english !== now) {
      attributes.set(element, (saved ?? new Map()).set(name, { polish: now, english }));
      element.setAttribute(name, english);
    }
  };
  const visit = (root: Node, onText: (node: Text) => void, onElement: (element: Element) => void) => {
    if (root instanceof Text) {
      onText(root);
      return;
    }
    if (!(root instanceof Element)) {
      return;
    }
    onElement(root);
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (node instanceof Text) {
        onText(node);
      } else {
        onElement(node as Element);
      }
    }
  };
  const translateTree = (root: Node) =>
    visit(root, doText, (element) => ATTRIBUTES.forEach((name) => doAttribute(element, name)));

  // Runs before the browser paints, so the Polish text is never seen.
  const observer = new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === "characterData") {
        doText(record.target as Text);
      } else if (record.type === "attributes") {
        doAttribute(record.target as Element, record.attributeName!);
      } else {
        record.addedNodes.forEach(translateTree);
      }
    }
  });
  translateTree(document.body);
  observer.observe(document.body, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: [...ATTRIBUTES],
  });

  return {
    translate,
    stop: () => {
      observer.disconnect();
      visit(
        document.body,
        (node) => {
          const saved = texts.get(node);
          if (saved && node.data === saved.english) {
            node.data = saved.polish;
          }
        },
        (element) =>
          attributes.get(element)?.forEach(({ polish, english }, name) => {
            if (element.getAttribute(name) === english) {
              element.setAttribute(name, polish);
            }
          })
      );
    },
  };
}
