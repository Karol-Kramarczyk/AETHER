"""Text for the voice: digits, units, abbreviations and Markdown become words; the written text stays as it was."""

from __future__ import annotations

import pytest

from aether.voice.text_normalizer import checked_pronunciations, normalize_for_speech

PL = [
    ("Procesor: 11%.", "Procesor: jedenaście procent."),
    ("Wolne: 37.8 GB", "Wolne: trzydzieści siedem przecinek osiem gigabajta"),
    ("Na zewnątrz -5°C", "Na zewnątrz minus pięć stopni Celsjusza"),
    ("Spotkanie o 21:45", "Spotkanie o dwudziestej pierwszej czterdzieści pięć"),
    ("Zgoda R2", "Zgoda er dwa"),
    ("Poziomy R0–R4", "Poziomy er zero do er cztery"),
    ("AETHER 1.0", "AETHER jeden kropka zero"),
    ("Pliki: 1218", "Pliki: tysiąc dwieście osiemnaście"),
]
EN = [
    ("37.8 GB free", "thirty-seven point eight gigabytes free"),
    ("Memory 54%", "Memory fifty-four percent"),
    ("It is -5°C", "It is minus five degrees Celsius"),
    ("Files: 1218", "Files: one thousand two hundred eighteen"),
]


@pytest.mark.parametrize(("written", "spoken"), PL)
def test_polish(written: str, spoken: str) -> None:
    assert normalize_for_speech(written, "pl") == spoken


@pytest.mark.parametrize(("written", "spoken"), EN)
def test_english(written: str, spoken: str) -> None:
    assert normalize_for_speech(written, "en").replace(" and ", " ") == spoken


def test_no_digit_is_left_in_an_ordinary_report() -> None:
    text = "CPU 11%, RAM 54% (8.7/16 GB), GPU 61°C, dysk C: 131 GB, 3 zadania, 12:05, wersja 2.1.3, od 5 do 10 s, 2026-12-30."
    for language in ("pl", "en"):
        spoken = normalize_for_speech(text, language)
        assert not any(sign.isdigit() for sign in spoken), spoken


def test_markdown_and_long_paths_are_cleaned() -> None:
    spoken = normalize_for_speech("## Wynik\n**Zapisano** w `C:\\Users\\Jan\\Documents\\raport.pdf`.", "pl")
    assert not set("#*`\\") & set(spoken)
    assert "raport" in spoken and "Users" not in spoken


def test_own_pronunciation_wins_and_does_not_touch_parts_of_words() -> None:
    own = {"AETHER": "eter", "GB": "giga"}
    spoken = normalize_for_speech("AETHER ma 2 GB. AETHERIUM zostaje.", "pl", own)
    assert spoken.startswith("eter ma") and "AETHERIUM" in spoken


@pytest.mark.parametrize("wrong", [{"a" * 41: "x"}, {"a": "x" * 81}, {"": "x"}, {str(i): "x" for i in range(101)}])
def test_the_pronunciation_map_has_limits(wrong: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        checked_pronunciations(wrong)
