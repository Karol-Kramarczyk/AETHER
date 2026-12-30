"""What surrounds a Whisper transcription: the words it should know and the sentences it makes up in silence."""

from __future__ import annotations

import re
import unicodedata

_NAMES = "AETHER, Discord, Spotify, VS Code, Chrome, Edge, YouTube, Wikipedia, Python, Git, GPU, RAM, R0, R1, R2, R3, R4"
# Written like ordinary speech: Whisper copies the style of the prompt.
PROMPTS = {
    "pl": f"Polecenie dla asystenta AETHER. Nazwy: {_NAMES}.",
    "en": f"A command for the assistant AETHER. Names: {_NAMES}.",
}

NO_SPEECH_LIMIT = 0.6
# Real speech in a quiet room stays above the first limit; below the second even a "certain" text is a guess.
_DOUBTFUL_LOGPROB = -0.45
_HOPELESS_LOGPROB = -1.25

# Anywhere in the text: credits of films and channels, never a command.
_CREDITS = (
    "napisy stworzone przez", "napisy wykonane przez", "napisy utworzone przez", "napisy tworzone przez", "napisy robione przez",
    "amara org", "dziekuje za obejrzenie", "dziekuje za ogladanie", "dziekuje za uwage", "dziekujemy za ogladanie",
    "dziekujemy za obejrzenie", "zapraszam do subskrypcji", "subskrybuj kanal", "zdjecia i montaz",
    "thank you for watching", "thanks for watching", "thank you so much for watching", "subtitles by", "captions by",
    "transcription by", "subscribe to the channel", "subscribe to my channel", "like and subscribe", "please subscribe",
)  # fmt: skip
# Only as the whole text and only when Whisper itself was not sure.
_FILLERS = frozenset(
    {"dziekuje", "dziekuje bardzo", "dzieki", "thank you", "thank you very much", "thanks", "you", "bye", "bye bye", "muzyka",
     "music", "oh", "uh", "um", "so", "i", "a"}
)  # fmt: skip


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.lower().replace("ł", "l"))
    return " ".join(re.findall(r"[^\W_]+", "".join(char for char in folded if not unicodedata.combining(char))))


_PLAIN_PROMPTS = tuple(f" {_plain(prompt)} " for prompt in PROMPTS.values())


def is_hallucination(text: str, no_speech_prob: float | None = None, avg_logprob: float | None = None) -> bool:
    """True for what Whisper writes when nobody spoke."""
    plain = _plain(text)
    if not plain:
        return True  # nothing, or punctuation alone
    silence, certainty = no_speech_prob or 0.0, avg_logprob if avg_logprob is not None else 0.0
    if silence > NO_SPEECH_LIMIT and certainty < _DOUBTFUL_LOGPROB or certainty < _HOPELESS_LOGPROB:
        return True
    if any(phrase in plain for phrase in _CREDITS):
        return True
    words = plain.split()
    if plain in _FILLERS and (silence > 0.25 or certainty < _DOUBTFUL_LOGPROB):
        return True
    # In silence the hint itself comes back: "Discord, Spotify, VS Code, Chrome".
    if len(words) >= 3 and any(f" {plain} " in prompt for prompt in _PLAIN_PROMPTS):
        return True
    # "tak tak tak tak tak" from a fan or a loop in the decoder.
    return len(words) >= 5 and len(set(words)) == 1


def same_words(heard: str, spoken: str) -> bool:
    """True when nearly everything that was heard is what AETHER has just said itself."""
    words, own = _plain(heard).split(), set(_plain(spoken).split())
    return len(words) >= 3 and sum(word in own for word in words) / len(words) >= 0.8
