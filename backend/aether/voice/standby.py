"""Standby: a local listener that wakes AETHER with "Hej AETHER".

A cheap energy detector cuts out short utterances; only their beginning (at most 2.5 s) is
transcribed, by faster-whisper on this computer. Audio and transcripts stay in RAM and nothing is
sent anywhere.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from aether.voice.segmenter import UtteranceSegmenter, rms_pcm16

WAKE_PROMPT = "Hej Aether, ej eter, Aether"
WAKE_PROMPTS = {"pl": WAKE_PROMPT, "en": "Hey Aether, hi Aether, Aether"}
DEFAULT_SENSITIVITY = 0.55
FRAGMENT_MS = 2500.0
# "Hej AETHER, otwórz notatnik": Whisper often keeps only the command, so the start is heard again.
_HEAD_BYTES = int(16000 * 1.2) * 2
_SAMPLE_RATE = 16000
_PHRASE_END_MS = 350.0
_QUIET_BEFORE_NEXT_MS = 300.0
_QUIET_LEVEL = 0.010

_GREETINGS = frozenset({"hej", "ej", "hey", "hei", "ei", "ey", "hai", "haj", "he", "e", "heja", "ehej", "okej", "hi", "hay",
                        "okay"})
# What is left of "AETHER" after `_sound`: Whisper spells the name differently almost every time.
_NAMES = ("aether", "eter", "ejter", "ajter")
# Real words that are one letter away from the name.
_NOT_NAMES = frozenset({"enter", "ester", "inter", "alter", "after", "etat", "ekler", "etap", "etui", "ete",
                        "elder", "outer", "eager"})
# Greeting and name written as one word; accepted only when nothing else was said.
_GLUED = frozenset({"hejeter", "hejejter", "hejajter", "ejeter", "ejejter", "hejter", "heeter", "heter", "hejeta"})


def _words(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text.lower().replace("ł", "l"))
    return re.findall(r"[a-z]+", "".join(c for c in folded if not unicodedata.combining(c)))


def _sound(word: str) -> str:
    """Rough Polish pronunciation, so that different spellings of one sound become equal."""
    for written, spoken in (
        ("th", "t"), ("tt", "t"), ("ae", "e"), ("ei", "ej"), ("ey", "ej"), ("ai", "aj"), ("ay", "aj"), ("y", "j"),
        ("ee", "e"), ("rr", "r"),
    ):
        word = word.replace(written, spoken)
    return word


def _one_edit_apart(a: str, b: str) -> bool:
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    short, long = sorted((a, b), key=len)
    return any(long[:i] + long[i + 1 :] == short for i in range(len(long)))


def _is_name(word: str, *, exact: bool) -> bool:
    sound = _sound(word)
    if sound in _NAMES:
        return True
    # "Peter" and "metr" are other words; the name always starts with a vowel.
    if exact or word in _NOT_NAMES or sound in _NOT_NAMES or sound[:1] not in {"a", "e", "i"}:
        return False
    return any(_one_edit_apart(sound, name) for name in _NAMES)


def min_speech_level(sensitivity: float) -> float:
    """Quietest speech worth recognizing: 0.010 at the default sensitivity, 0.005 at the highest."""
    return round(0.0165 - 0.0118 * max(0.1, min(1.0, sensitivity)), 4)


def matches_wake_phrase(
    text: str, *, allow_short_alias: bool = True, sensitivity: float = DEFAULT_SENSITIVITY
) -> bool:
    """True when the utterance starts with "Hej/Hey/Hi AETHER" (in any spelling) or the short alias "AETHER".

    Low sensitivity accepts only names that sound exactly right; high also a slightly garbled name said alone.
    """
    words = _words(text)
    strict = sensitivity < 0.3
    # On near-silence Whisper repeats its own hint: "Aether, ej eter, ej eter, ej eter".
    if not words or sum(_is_name(word, exact=True) for word in words) >= 3:
        return False
    for index, word in enumerate(words[:3]):
        rest = words[index + 1 : index + 3]
        if word in _GREETINGS and rest:
            # "Hej, e-ter" and "Hej a eter" also happen.
            if _is_name(rest[0], exact=strict) or (len(rest) == 2 and _is_name("".join(rest), exact=True)):
                return True
    if allow_short_alias:
        # "Either way we go" is an ordinary English sentence; "either" alone is how Whisper hears the name.
        if _is_name(words[0], exact=True) and (words[0] != "either" or len(words) == 1):
            return True
        if sensitivity >= 0.8 and len(words) == 1 and _is_name(words[0], exact=False):
            return True
        if words[0] != "either" and len(words) <= 2 and any(_is_name(word, exact=True) for word in words):
            return True
    return len(words) == 1 and _sound(words[0]) in _GLUED


def starts_with_greeting(text: str) -> bool:
    words = _words(text)
    return bool(words) and (words[0] in _GREETINGS or words[0].startswith("hej"))


def recognize_wake_phrase(
    pcm: bytes,
    transcribe: Callable[[bytes], str],
    *,
    allow_short_alias: bool = True,
    sensitivity: float = DEFAULT_SENSITIVITY,
) -> tuple[str, bool]:
    """Return what was heard and whether it calls AETHER."""
    text = transcribe(pcm).strip()

    def calls(heard: str) -> bool:
        return matches_wake_phrase(heard, allow_short_alias=allow_short_alias, sensitivity=sensitivity)

    if calls(text):
        return text, True
    # A greeting that was understood belongs to somebody else ("Hej, ale to ładne").
    if text and not starts_with_greeting(text) and len(pcm) > _HEAD_BYTES * 1.2:
        head = transcribe(pcm[:_HEAD_BYTES]).strip()
        if calls(head):
            return f"{head} {text}", True
    return text, False


def _new_segmenter() -> UtteranceSegmenter:
    return UtteranceSegmenter(
        end_silence_ms=_PHRASE_END_MS, min_speech_ms=200.0, max_utterance_ms=FRAGMENT_MS, pre_roll_ms=300.0, min_run_ms=0.0
    )


def speech_fragments(pcm: bytes, sensitivity: float = DEFAULT_SENSITIVITY) -> list[bytes]:
    """The utterances that live listening would cut out of this recording."""
    segmenter = _new_segmenter()
    segmenter.set_min_level(min_speech_level(sensitivity))
    block = 1280 * 2
    padded = pcm + b"\0" * block * 8
    parts = (segmenter.feed(padded[i : i + block]) for i in range(0, len(padded), block))
    return [part for part in parts if part]


@dataclass(frozen=True, slots=True)
class HeardPhrase:
    text: str
    matched: bool
    at: str
    error: str | None = None


class StandbyListener:
    """Feeds on live microphone blocks and reports every short utterance it understood.

    Recognition runs on its own thread, so capture never waits for it. At most one fragment waits:
    with a television on, old speech is dropped instead of piling up.
    """

    def __init__(
        self,
        transcribe: Callable[[bytes], str],
        on_phrase: Callable[[HeardPhrase], None],
        *,
        allow_short_alias: Callable[[], bool] = lambda: True,
        sensitivity: Callable[[], float] = lambda: DEFAULT_SENSITIVITY,
    ) -> None:
        self._transcribe = transcribe
        self._on_phrase = on_phrase
        self._allow_short_alias = allow_short_alias
        self._sensitivity = sensitivity
        self._quiet_level = _QUIET_LEVEL
        self._segmenter = _new_segmenter()
        self._lock = threading.Lock()
        self._pending: bytes | None = None
        self._busy = False
        self._generation = 0
        self._need_quiet_ms = 0.0

    def reset(self) -> None:
        """Forget everything heard so far; a recognition already in progress is not reported."""
        self._quiet_level = min_speech_level(self._sensitivity())
        self._segmenter.set_min_level(self._quiet_level)
        self._segmenter.reset()
        with self._lock:
            self._generation += 1
            self._pending = None
            self._need_quiet_ms = 0.0

    def feed(self, pcm: bytes) -> None:
        if self._need_quiet_ms > 0:
            # The wake phrase opens an utterance; the rest of a long one is not worth recognizing.
            quiet = rms_pcm16(pcm) < self._quiet_level
            block_ms = len(pcm) / 2 / _SAMPLE_RATE * 1000.0
            self._need_quiet_ms = self._need_quiet_ms - block_ms if quiet else _QUIET_BEFORE_NEXT_MS
            return
        fragment = self._segmenter.feed(pcm)
        if fragment is None:
            return
        if len(fragment) / 2 / _SAMPLE_RATE * 1000.0 >= FRAGMENT_MS:
            self._need_quiet_ms = _QUIET_BEFORE_NEXT_MS
        with self._lock:
            self._pending = fragment
            if self._busy:
                return
            self._busy = True
        threading.Thread(target=self._recognize, name="aether-standby", daemon=True).start()

    def _recognize(self) -> None:
        while True:
            with self._lock:
                fragment, self._pending = self._pending, None
                generation = self._generation
                if fragment is None:
                    self._busy = False
                    return
            text, matched, error = "", False, None
            try:
                text, matched = recognize_wake_phrase(
                    fragment,
                    self._transcribe,
                    allow_short_alias=self._allow_short_alias(),
                    sensitivity=self._sensitivity(),
                )
            except Exception as exc:
                error = str(exc)
            with self._lock:
                stale = generation != self._generation
            if not stale and (text or error):
                self._on_phrase(HeardPhrase(text[:200], matched, datetime.now(timezone.utc).isoformat(), error))
