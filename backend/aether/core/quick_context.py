"""What is in the clipboard: an error, code, a foreign text or an ordinary one. Decided locally, without AI."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

ContextKind = Literal["error", "code", "foreign", "text"]

_ERROR = re.compile(
    r"Traceback \(most recent call last\)|^\s*(?:[\w.]+\.)?[A-Z]\w*(?:Error|Exception|Warning)\b\s*[:(]|\berror(?:\[E\d+\]| TS\d+|:)|"
    r"npm ERR!|panicked at|^\s+at .+:\d+:\d+\)?$|\bfatal(?: error)?:|^E\s{3,}\w|Segmentation fault|\bHTTP/?\S* [45]\d\d\b",
    re.MULTILINE | re.IGNORECASE,
)
_ERROR_LINE = re.compile(
    r"^\s*(?P<line>(?:[\w.]*(?:Error|Exception)\b.*|.*\berror(?:\[E\d+\]| TS\d+|:).*|npm ERR!.*|.*\bfatal(?: error)?:.*|.*panicked at.*))$",
    re.MULTILINE | re.IGNORECASE,
)
_PLACE = re.compile(r"File \"(?P<file>[^\"]+)\", line (?P<line>\d+)|(?P<file2>[\w./\\-]+\.\w{1,4})[:(](?P<line2>\d+)")
_CODE = re.compile(
    r"^\s*(?:def |class |import |from \S+ import |const |let |var |function |export |public |private |fn |use |#include|"
    r"SELECT |INSERT |UPDATE |CREATE |async |return\b|if \(|for \(|while \(|@\w+|</?\w+[^>]*>)|[{};]\s*$|=>|:=|^\s*\w+\s*=\s*\S",
    re.MULTILINE,
)
_LANGUAGES = {
    "Python": r"^\s*(?:def \w+\(|from \S+ import |import \w+$|class \w+.*:$|elif )", "SQL": r"^\s*(?:SELECT|INSERT|UPDATE|CREATE) ",
    "Rust": r"\bfn \w+|\blet mut |\bimpl ", "C/C++": r"#include|std::", "HTML": r"^\s*</?(?:div|html|p|span|a|ul|body)\b",
    "TypeScript/JavaScript": r"\b(?:const|let|function|export|interface)\b|=>",
}
_COMMON = {
    "pl": "i w na z do nie się że to jest jak po od za co ale dla o jego tak przez są czy oraz który która można".split(),
    "en": "the and of to in is that for it with as on are this be was by have from or not you your can which will".split(),
    "de": "der die und das ist nicht ein eine zu mit den auf für im dem von sich auch es werden wird oder".split(),
    "fr": "le la les et des est une un dans pour que qui sur pas avec ne vous nous au du plus sont".split(),
    "es": "el la los las que y de en un una es por con para no se su del al como más pero son".split(),
}
_LANGUAGE_NAMES = {"pl": "polski", "en": "angielski", "de": "niemiecki", "fr": "francuski", "es": "hiszpański"}


@dataclass(frozen=True, slots=True)
class Verdict:
    kind: ContextKind
    title: str
    detail: str


def detect_language(text: str) -> str | None:
    """The language with the most common words; None for a text that is too short or not a sentence."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    if len(words) < 3:
        return None
    scores = {language: sum(word in common for word in words) for language, common in _COMMON.items()}
    if re.search(r"[ąćęłńśźż]", text.lower()):
        scores["pl"] += 3
    best = max(scores, key=lambda language: scores[language])
    return best if scores[best] else None


def classify(text: str, language: str = "pl") -> Verdict:
    """``text`` is already masked; the detail is the one line worth seeing at once."""
    text = text.strip()
    if _ERROR.search(text):
        lines = [match["line"].strip() for match in _ERROR_LINE.finditer(text)]
        place = [match for match in _PLACE.finditer(text)]
        where = ""
        if place:
            file, line = place[-1]["file"] or place[-1]["file2"], place[-1]["line"] or place[-1]["line2"]
            where = f" · {re.split(r'[\\/]', file)[-1]}:{line}"
        return Verdict("error", "Wykryto błąd", f"{(lines[-1] if lines else text.splitlines()[0])[:200]}{where}")
    lines = [line for line in text.splitlines() if line.strip()]
    if lines and sum(bool(_CODE.search(line)) for line in lines) / len(lines) >= (0.34 if len(lines) > 2 else 0.5):
        name = next((name for name, pattern in _LANGUAGES.items() if re.search(pattern, text, re.MULTILINE)), "kod")
        return Verdict("code", "Wykryto kod", f"{name} · {len(lines)} wierszy" if len(lines) != 1 else name)
    spoken = detect_language(text)
    if spoken is not None and spoken != language:
        return Verdict("foreign", "Tekst obcojęzyczny", _LANGUAGE_NAMES[spoken])
    return Verdict("text", "Zwykły tekst", f"{len(text.split())} słów")
