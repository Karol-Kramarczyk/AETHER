"""Turn (streamed) Markdown replies into short, speakable sentences."""

from __future__ import annotations

import re

CODE_BLOCK_NOTICE = "Szczegóły kodu masz na ekranie."
_FENCE = "```"
_MIN_SENTENCE_CHARS = 12
_MAX_SEGMENT_CHARS = 350
_ABBREVIATIONS = frozenset(
    "np m.in tzn tj itd itp ok dr inż mgr prof ul nr str godz min sek tys mln mld zob wg ang pl św ew al r w".split()
)
_BOUNDARY = re.compile(r"\n+|[.!?…]+[\"'”»)\]*_`]*\s+")
_EMOJI = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\ufe0f\u200d]")


def sanitize_text_for_tts(text: str) -> str:
    """Remove Markdown, code blocks and URLs that sound like noise when read aloud."""
    out = re.sub(r"```.*?(?:```|\Z)", f"\n{CODE_BLOCK_NOTICE}\n", text, flags=re.DOTALL)
    out = re.sub(r"!?\[([^\]]+)\]\([^)]*\)", r"\1", out)
    out = re.sub(r"https?://([^/\s)]+)[^\s)]*", r"\1", out)
    out = out.replace("`", "")
    out = re.sub(r"^\s{0,3}#{1,6}\s+", "", out, flags=re.MULTILINE)
    out = re.sub(r"^\s*(?:[-*+•]|>)\s+", "", out, flags=re.MULTILINE)
    out = re.sub(r"^\s*\|?[\s:|*_-]{3,}\|?\s*$", "", out, flags=re.MULTILINE)
    out = re.sub(r"^\s*\||\|\s*$", "", out, flags=re.MULTILINE).replace("|", ", ")
    out = re.sub(r"\*\*|__|~~", "", out)
    # Emphasis asterisks touch a word on one side only; "2 * 3" and "2*3" stay intact.
    out = re.sub(r"(?<!\w)\*(?=\S)|(?<=\S)\*(?!\w)", "", out)
    out = _EMOJI.sub("", out)
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r"\s*\n\s*", "\n", out)
    return out.strip()


class SentenceSplitter:
    """Collects streamed text and releases complete sentences, never cutting a code block."""

    def __init__(self) -> None:
        self._buffer = ""

    def push(self, delta: str) -> list[str]:
        self._buffer += delta
        return self._release(final=False)

    def flush(self) -> list[str]:
        segments = self._release(final=True)
        rest, self._buffer = self._buffer, ""
        return segments + self._speakable(rest)

    def _release(self, *, final: bool) -> list[str]:
        segments: list[str] = []
        while self._buffer:
            fence = self._buffer.find(_FENCE)
            if fence == 0:
                end = self._buffer.find(_FENCE, len(_FENCE))
                if end < 0:
                    break  # wait for the closing fence
                cut = end + len(_FENCE)
            else:
                cut = self._sentence_end(self._buffer if fence < 0 else self._buffer[:fence])
                if cut == 0 and fence > 0:
                    cut = fence
                if cut == 0:
                    break
            segments += self._speakable(self._buffer[:cut])
            self._buffer = self._buffer[cut:]
        return segments

    @staticmethod
    def _sentence_end(text: str) -> int:
        for match in _BOUNDARY.finditer(text):
            before = text[: match.start()]
            if match.group().startswith("\n"):
                if before.strip():
                    return match.end()
                continue
            words = before.split()
            last_word = words[-1].lower().lstrip("(\"'„*_") if words else ""
            if match.group().startswith(".") and (last_word in _ABBREVIATIONS or last_word.isdigit()):
                continue
            if len(before.strip()) >= _MIN_SENTENCE_CHARS:
                return match.end()
        return 0

    @staticmethod
    def _speakable(raw: str) -> list[str]:
        text = sanitize_text_for_tts(raw)
        parts: list[str] = []
        while len(text) > _MAX_SEGMENT_CHARS:
            cut = max(text.rfind(" ", 0, _MAX_SEGMENT_CHARS), text.rfind("\n", 0, _MAX_SEGMENT_CHARS))
            cut = cut if cut > 0 else _MAX_SEGMENT_CHARS
            parts.append(text[:cut].strip())
            text = text[cut:].strip()
        parts.append(text)
        return [part for part in parts if any(ch.isalnum() for ch in part)]
