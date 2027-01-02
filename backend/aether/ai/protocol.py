"""The "Protocol" manner outside of the prompt: tidying texts and turning long answers into short spoken reports."""

from __future__ import annotations

import re
from typing import Any

from aether.voice.speech_text import _EMOJI, SentenceSplitter

MAX_REPORT_SENTENCES = 2
_LIST_ITEMS_FOR_REPORT = 3
_CODE = re.compile(r"(```.*?(?:```|\Z)|`[^`\n]*`)", re.DOTALL)
_LIST_ITEM = re.compile(r"^\s*(?:[-*+•]|\d{1,3}[.)])\s+\S")
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_RULE = re.compile(r"^\s*\|?[\s:|-]*-{2,}[\s:|-]*\|?\s*$")
_OPENING = re.compile(
    r"^\s*(?:(?:oczywiście|jasne|pewnie|świetnie|super|chętnie(?: pomogę)?|z przyjemnością|świetne pytanie|dobre pytanie|"
    r"of course|sure(?: thing)?|certainly|absolutely|great(?: question)?|good question|happy to help|no problem)\s*[!.,:–—-]+\s*)+",
    re.IGNORECASE,
)
_CLOSING = re.compile(
    r"(?:^|(?<=[.!?])\s+|\n\s*)(?:daj znać|w razie (?:pytań|potrzeby)|jeśli (?:potrzebujesz|chcesz|masz)[^.!?\n]*,? (?:daj znać|pytaj|napisz)|"
    r"chętnie pomogę|let me know|feel free|if you (?:need|have|want)[^.!?\n]*,? (?:let me know|just ask|feel free))[^.!?\n]*[.!?]*\s*$",
    re.IGNORECASE,
)
_MUTATING_WORDS = re.compile(r"^(?:Wykonano|Przyjęto|Odmowa|Ostrzeżenie|Podgląd)\b")


def _capitalized(text: str) -> str:
    return text[:1].upper() + text[1:]


def tidy(text: str) -> str:
    """No exclamation marks, emoji, eager openings or offers of help. Code is left exactly as it is."""
    parts = _CODE.split(text)
    if not parts[0].strip() and len(parts) == 1:
        return text
    if opening := _OPENING.match(parts[0]):
        rest = parts[0][opening.end() :]
        parts[0] = _capitalized(rest) if rest else rest
    if len(parts[-1].strip()) and (closing := _CLOSING.search(parts[-1])):
        parts[-1] = parts[-1][: closing.start()]
    for at in range(0, len(parts), 2):
        part = _EMOJI.sub("", parts[at])
        part = re.sub(r"\?!+|!+\?", "?", part)
        part = re.sub(r"!+(?=[\"'”»)*_\]]*(?:\s|$))", ".", part)
        parts[at] = re.sub(r"(?<=\S) {2,}(?=\S)", " ", part)
    done = "".join(parts).strip()
    return done or text.strip()


def tool_report(summary: str, *, changed: bool) -> str:
    """A finished operation starts with its status: "Wykonano. …"."""
    text = tidy(summary)
    return f"Wykonano. {text}" if changed and not _MUTATING_WORDS.match(text) else text


def refusal(message: str) -> str:
    """The reason why something was not done; a hard R4 stop is named first."""
    text = tidy(message)
    critical = re.search(r"\bR4\b", text) and not text.startswith("Odmowa")
    return f"Odmowa. Operacja narusza politykę R4. {text}" if critical else text


def _notice(kind: str, count: int, english: bool) -> str:
    if kind == "code":
        return "Code is on the screen." if english else "Kod na ekranie."
    if english:
        return f"Items: {count}. Details are on the screen."
    return f"Pozycje: {count}. Szczegóły na ekranie."


class ReportSplitter(SentenceSplitter):
    """Spoken version of a streamed answer. The first two sentences are read at once; the rest waits until it is known
    whether the answer has a table, a list or code. If it has, only a short notice about them follows."""

    def __init__(self, *, english: bool) -> None:
        super().__init__()
        self._english = english
        self._line = ""
        self._items = self._rows = 0
        self._code = self._in_code = False
        self._spoken = 0
        self._waiting: list[str] = []

    def push(self, delta: str) -> list[str]:
        prose = self._prose(delta, final=False)
        return self._hand_out(super().push(prose)) if prose else []

    def flush(self) -> list[str]:
        prose = self._prose("", final=True)
        ready = self._hand_out((super().push(prose) if prose else []) + super().flush())
        if not (self._code or self._rows or self._items >= _LIST_ITEMS_FOR_REPORT):
            return ready + self._waiting
        kind = "code" if self._code and not self._rows and not self._items else "items"
        return [*ready, _notice(kind, max(self._rows - 1, 0) or self._items, self._english)]

    def _hand_out(self, sentences: list[str]) -> list[str]:
        room = max(0, MAX_REPORT_SENTENCES - self._spoken)
        now, later = sentences[:room], sentences[room:]
        self._spoken += len(now)
        self._waiting += later
        return now

    def _prose(self, delta: str, *, final: bool) -> str:
        """Whole lines without code, tables and list items; the last line waits until it is complete."""
        *lines, self._line = (self._line + delta).split("\n")
        if final and self._line:
            lines, self._line = [*lines, self._line], ""
        kept = []
        for line in lines:
            if line.lstrip().startswith("```"):
                self._in_code = not self._in_code
                self._code = True
            elif self._in_code:
                continue
            elif _TABLE_ROW.match(line):
                self._rows += not _TABLE_RULE.match(line)
            elif _LIST_ITEM.match(line):
                self._items += 1
                self._waiting += self._speakable(line)  # one or two items are read like sentences
            else:
                kept.append(line)
        # A line that is clearly prose does not have to wait for its end, so speech starts early.
        if not final and self._line and not self._in_code and re.match(r"\s*[^\W\d_]", self._line):
            cut = max(self._line.rfind(mark) for mark in (". ", "? ", "! ")) + 2
            if cut >= 2:
                kept.append(self._line[:cut])
                self._line = self._line[cut:]
                return "\n".join(kept)
        return "".join(f"{line}\n" for line in kept)


_PROCESS_LABELS: dict[str, str] = {
    "firefox": "Firefox",
    "chrome": "Chrome",
    "msedge": "Edge",
    "code": "VS Code",
    "python": "Python",
    "pythonw": "Python",
    "node": "Node",
    "discord": "Discord",
    "spotify": "Spotify",
    "steam": "Steam",
    "explorer": "Eksplorator",
    "notepad": "Notatnik",
    "windowsterminal": "Windows Terminal",
    "wt": "Windows Terminal",
    "dwm": "Menedżer okien",
    "svchost": "Usługi Windows",
    "msmpeng": "Windows Defender",
    "ollama": "Ollama",
    "docker": "Docker",
    "com.docker.backend": "Docker",
}
_EXE_MB_ITEM = re.compile(r"\b([A-Za-z0-9._-]+)\.exe\s*\(\s*[\d.,]+\s*(?:MB|GB|%)\s*\)", re.IGNORECASE)
_PID_PAREN = re.compile(r"\s*\(\s*PID\s+\d+\s*\)", re.IGNORECASE)
_VERDICT_LINE = re.compile(r"^\s*(?:\*{0,2})(werdykt|verdict)\s*:\s*(.+)$", re.IGNORECASE | re.MULTILINE)


def short_process_name(raw: str) -> str:
    """Turn 'firefox.exe' or 'Code.exe' into a clean spoken program name."""
    cleaned = raw.strip().replace("\\", "/").rsplit("/", 1)[-1]
    stem = re.sub(r"\.exe$", "", cleaned, flags=re.IGNORECASE).strip()
    if not stem:
        return raw.strip()
    known = _PROCESS_LABELS.get(stem.lower())
    if known:
        return known
    return stem[:1].upper() + stem[1:]


def _join_names(names: list[str], *, english: bool) -> str:
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    conj = " and " if english else " i "
    return ", ".join(names[:-1]) + conj + names[-1]


def concise_process_spoken_summary(
    processes: list[dict[str, Any]], *, sort_by: str = "ram", english: bool = False
) -> str:
    """Top 3 unique process names without .exe or fractional MB, ready for TTS."""
    unique: list[str] = []
    seen: set[str] = set()
    for proc in processes:
        name = short_process_name(str(proc.get("name") or ""))
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        unique.append(name)
        if len(unique) >= 3:
            break
    if not unique:
        return "No process data available." if english else "Brak danych o procesach."
    joined = _join_names(unique, english=english)
    if sort_by == "cpu":
        return f"Most CPU is used by: {joined}." if english else f"Najbardziej obciążają procesor: {joined}."
    return f"Most memory is used by: {joined}." if english else f"Najwięcej pamięci używają: {joined}."


def extract_decide_verdict(text: str) -> str | None:
    """Return only the 1-sentence verdict from a /decide reply."""
    matches = list(_VERDICT_LINE.finditer(text))
    if matches:
        match = matches[-1]
        label = match.group(1).capitalize()
        body = match.group(2).strip().strip("*_")
        return f"{label}: {body}" if body else None
    lines = [line.strip().strip("*_") for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else None


class VerdictOnlySplitter(SentenceSplitter):
    """For /decide: collects the full streamed reply silently and speaks only the final verdict."""

    def __init__(self, *, english: bool = False) -> None:
        super().__init__()
        self._english = english
        self._collected: list[str] = []

    def push(self, delta: str) -> list[str]:
        self._collected.append(delta)
        return []

    def flush(self) -> list[str]:
        full = "".join(self._collected).strip()
        self._collected.clear()
        verdict = extract_decide_verdict(full) or full
        return self._speakable(tidy(verdict))


def spoken_report(text: str, *, english: bool) -> str:
    """The same for a complete text, with concise handling for /decide verdicts and process lists."""
    cleaned = _PID_PAREN.sub("", text)
    if _VERDICT_LINE.search(cleaned) and re.search(r"^\s*[+-]\s+\S", cleaned, re.MULTILINE):
        verdict = extract_decide_verdict(cleaned)
        if verdict:
            return tidy(verdict)
    exe_matches = _EXE_MB_ITEM.findall(cleaned)
    if len(exe_matches) >= 2:
        sort_by = "cpu" if re.search(r"\bCPU\b", cleaned) and not re.search(r"\bRAM\b", cleaned) else "ram"
        return concise_process_spoken_summary([{"name": item} for item in exe_matches], sort_by=sort_by, english=english)
    splitter = ReportSplitter(english=english)
    return " ".join([*splitter.push(tidy(cleaned)), *splitter.flush()]) or cleaned


def styled_result(result: Any, *, changed: bool) -> Any:
    """The final result of a task with its summary in the Protocol manner."""
    if not isinstance(result, dict) or not isinstance(result.get("summary"), str) or result.get("dry_run"):
        return result
    return {**result, "summary": tool_report(result["summary"], changed=changed)}
