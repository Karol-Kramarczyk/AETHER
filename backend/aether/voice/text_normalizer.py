"""Digits, units and abbreviations as words, for the speech engines only.

Called right before synthesis. The chat, tables and logs keep the original text.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import NamedTuple

from aether.voice.speech_text import sanitize_text_for_tts

MAX_PRONUNCIATIONS = 100
MAX_PATTERN_CHARS = 40
MAX_SPOKEN_CHARS = 80
_MAX_SPOKEN_DIGITS = 12

# -- whole numbers ---------------------------------------------------------------------------------

_PL_SMALL = (
    "zero jeden dwa trzy cztery pięć sześć siedem osiem dziewięć dziesięć jedenaście dwanaście trzynaście czternaście "
    "piętnaście szesnaście siedemnaście osiemnaście dziewiętnaście"
).split()
_PL_TENS = "_ _ dwadzieścia trzydzieści czterdzieści pięćdziesiąt sześćdziesiąt siedemdziesiąt osiemdziesiąt dziewięćdziesiąt".split()
_PL_HUNDREDS = "_ sto dwieście trzysta czterysta pięćset sześćset siedemset osiemset dziewięćset".split()
_PL_SCALES = (("", "", ""), ("tysiąc", "tysiące", "tysięcy"), ("milion", "miliony", "milionów"), ("miliard", "miliardy", "miliardów"))
_EN_SMALL = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen"
).split()
_EN_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
_EN_SCALES = ("", "thousand", "million", "billion")


def _plural(count: int) -> int:
    """Polish has three forms: 1 minuta, 2–4 minuty, 5 minut."""
    if count == 1:
        return 0
    return 1 if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14) else 2


def _groups(number: int) -> list[int]:
    found = []
    while number:
        number, rest = divmod(number, 1000)
        found.append(rest)
    return found


def _pl_below_thousand(number: int, feminine: bool = False) -> list[str]:
    words = [_PL_HUNDREDS[number // 100]] if number >= 100 else []
    rest = number % 100
    if rest >= 20:
        words.append(_PL_TENS[rest // 10])
        rest %= 10
    if rest:
        if feminine and rest == 2:
            words.append("dwie")
        elif feminine and number == 1:
            words.append("jedna")
        else:
            words.append(_PL_SMALL[rest])
    return words


def _polish(number: int, feminine: bool = False) -> str:
    if not number:
        return "zero"
    words: list[str] = []
    for scale, group in reversed(list(enumerate(_groups(number)))):
        if not group:
            continue
        if scale:
            words += [] if group == 1 else _pl_below_thousand(group)
            words.append(_PL_SCALES[scale][_plural(group)])
        else:
            words += _pl_below_thousand(group, feminine and (number == 1 or group % 10 == 2))
    return " ".join(words)


def _english(number: int, _feminine: bool = False) -> str:
    if not number:
        return "zero"
    words: list[str] = []
    for scale, group in reversed(list(enumerate(_groups(number)))):
        if not group:
            continue
        rest = group % 100
        if group >= 100:
            words += [_EN_SMALL[group // 100], "hundred"]
        if rest >= 20:
            words.append(_EN_TENS[rest // 10] + (f"-{_EN_SMALL[rest % 10]}" if rest % 10 else ""))
        elif rest:
            words.append(_EN_SMALL[rest])
        if scale:
            words.append(_EN_SCALES[scale])
    return " ".join(words)


# -- Polish ordinals, needed for hours and dates -----------------------------------------------------

_PL_ORDINAL = (
    "zerow pierwsz drug trzec czwart piąt szóst siódm ósm dziewiąt dziesiąt jedenast dwunast trzynast czternast piętnast "
    "szesnast siedemnast osiemnast dziewiętnast"
).split()
_PL_ORDINAL_TENS = "_ _ dwudziest trzydziest czterdziest pięćdziesiąt sześćdziesiąt siedemdziesiąt osiemdziesiąt dziewięćdziesiąt".split()
_ENDINGS = {
    # (after a hard stem, "drug-", "trzec-")
    "nominative": ("a", "a", "ia"), "oblique": ("ej", "iej", "iej"), "instrumental": ("ą", "ą", "ią"),
    "genitive": ("ego", "iego", "iego"),
}  # fmt: skip


def _pl_ordinal(number: int, case: str) -> str:
    """1–99: feminine hours and the masculine genitive of days and years."""
    hard, drug, trzec = _ENDINGS[case]
    words = [_PL_ORDINAL_TENS[number // 10] + hard] if number >= 20 else []
    rest = number % 10 if number >= 20 else number
    if rest or number < 20:
        words.append(_PL_ORDINAL[rest] + (drug if rest == 2 else trzec if rest == 3 else hard))
    return " ".join(words)


_PL_MONTHS = "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia".split()
_EN_MONTHS = "January February March April May June July August September October November December".split()


def _pl_year(year: int) -> str:
    century, rest = year - year % 100, year % 100
    return f"{_polish(century)} {_pl_ordinal(rest, 'genitive')} roku" if rest else f"rok {_polish(year)}"


def _date(day: int, month: int, year: int, polish: bool) -> str | None:
    if not (1 <= day <= 31 and 1 <= month <= 12 and 1000 <= year <= 2999):
        return None
    if polish:
        return f"{_pl_ordinal(day, 'genitive')} {_PL_MONTHS[month - 1]}, {_pl_year(year)}"
    return f"{_EN_MONTHS[month - 1]} {_english(day)}, {_english(year)}"


def _clock(before: str, hour: int, minute: int, second: int | None, polish: bool) -> str:
    if not polish:
        if minute == 0 and second is None:
            return f"{_english(hour)} {'hundred' if hour > 12 or hour == 0 else 'o’clock'}"
        spoken = f"{_english(hour)} {_english(minute) if minute >= 10 else f'oh {_english(minute)}'}"
        return f"{spoken} and {_english(second)} seconds" if second is not None else spoken
    word = before.lower()
    case = "instrumental" if word in {"przed", "między"} else "oblique" if word in _PL_OBLIQUE else "nominative"
    spoken = _pl_ordinal(hour, case)
    if minute or second is not None:
        spoken += f" {_polish(minute) if minute >= 10 else f'zero {_polish(minute)}'}"
    return f"{spoken} i {_polish(second, True)} {_PL_UNITS['s'].forms[_plural(second)]}" if second is not None else spoken


_PL_OBLIQUE = frozenset({"o", "po", "od", "do", "około", "godzinie", "godziny", "ok."})

# -- units and abbreviations -------------------------------------------------------------------------


class _Unit(NamedTuple):
    forms: tuple[str, str, str]  # 1, 2–4, 5+
    part: str  # after a fraction: "trzydzieści siedem przecinek osiem gigabajta"
    feminine: bool = False


def _unit(one: str, few: str, many: str, part: str, feminine: bool = False, tail: str = "") -> _Unit:
    return _Unit((one + tail, few + tail, many + tail), part + tail, feminine)


def _regular(stem: str, tail: str = "") -> _Unit:
    return _unit(stem, f"{stem}y", f"{stem}ów", f"{stem}a", tail=tail)


_PER_SECOND = " na sekundę"
_PL_UNITS: dict[str, _Unit] = {
    "%": _unit("procent", "procent", "procent", "procent"),
    "°C": _unit("stopień", "stopnie", "stopni", "stopnia", tail=" Celsjusza"),
    "°F": _unit("stopień", "stopnie", "stopni", "stopnia", tail=" Fahrenheita"),
    "°": _unit("stopień", "stopnie", "stopni", "stopnia"),
    **{key: _regular(name) for key, name in (
        ("B", "bajt"), ("KB", "kilobajt"), ("kB", "kilobajt"), ("MB", "megabajt"), ("GB", "gigabajt"), ("TB", "terabajt"),
        ("W", "wat"), ("V", "wolt"),
    )},
    **{f"{key}/s": _regular(name, _PER_SECOND) for key, name in (
        ("KB", "kilobajt"), ("kB", "kilobajt"), ("MB", "megabajt"), ("GB", "gigabajt"), ("kb", "kilobit"), ("Mb", "megabit"),
        ("Gb", "gigabit"),
    )},
    **{key: _unit(f"{name}herc", f"{name}herce", f"{name}herców", f"{name}herca") for key, name in (
        ("Hz", ""), ("kHz", "kilo"), ("MHz", "mega"), ("GHz", "giga"),
    )},
    "ms": _unit("milisekunda", "milisekundy", "milisekund", "milisekundy", True),
    "s": _unit("sekunda", "sekundy", "sekund", "sekundy", True),
    "min": _unit("minuta", "minuty", "minut", "minuty", True),
    "h": _unit("godzina", "godziny", "godzin", "godziny", True),
    "FPS": _unit("klatka", "klatki", "klatek", "klatki", True, _PER_SECOND),
    "RPM": _unit("obrót", "obroty", "obrotów", "obrotu", tail=" na minutę"),
    "zł": _unit("złoty", "złote", "złotych", "złotego"), "PLN": _unit("złoty", "złote", "złotych", "złotego"),
    "€": _unit("euro", "euro", "euro", "euro"), "$": _unit("dolar", "dolary", "dolarów", "dolara"),
    "km/h": _unit("kilometr", "kilometry", "kilometrów", "kilometra", tail=" na godzinę"),
    **{key: _unit(f"{name}metr", f"{name}metry", f"{name}metrów", f"{name}metra") for key, name in (
        ("mm", "mili"), ("cm", "centy"), ("m", ""), ("km", "kilo"),
    )},
    "kg": _regular("kilogram"), "g": _regular("gram"), "dB": _unit("decybel", "decybele", "decybeli", "decybela"),
    "px": _unit("piksel", "piksele", "pikseli", "piksela"),
}  # fmt: skip
_EN_UNITS: dict[str, tuple[str, str]] = {
    "%": ("percent", "percent"), "°C": ("degree Celsius", "degrees Celsius"),
    "°F": ("degree Fahrenheit", "degrees Fahrenheit"), "°": ("degree", "degrees"),
    **{key: (name, f"{name}s") for key, name in (
        ("B", "byte"), ("KB", "kilobyte"), ("kB", "kilobyte"), ("MB", "megabyte"), ("GB", "gigabyte"), ("TB", "terabyte"),
        ("W", "watt"), ("V", "volt"), ("ms", "millisecond"), ("s", "second"), ("min", "minute"), ("h", "hour"),
        ("mm", "millimeter"), ("cm", "centimeter"), ("m", "meter"), ("km", "kilometer"), ("kg", "kilogram"), ("g", "gram"),
        ("dB", "decibel"), ("px", "pixel"), ("$", "dollar"),
    )},
    **{f"{key}/s": (f"{name} per second", f"{name}s per second") for key, name in (
        ("KB", "kilobyte"), ("kB", "kilobyte"), ("MB", "megabyte"), ("GB", "gigabyte"), ("kb", "kilobit"), ("Mb", "megabit"),
        ("Gb", "gigabit"),
    )},
    "Hz": ("hertz", "hertz"), "kHz": ("kilohertz", "kilohertz"), "MHz": ("megahertz", "megahertz"),
    "GHz": ("gigahertz", "gigahertz"), "FPS": ("frame per second", "frames per second"),
    "RPM": ("revolution per minute", "revolutions per minute"), "km/h": ("kilometer per hour", "kilometers per hour"),
    "zł": ("zloty", "zlotys"), "PLN": ("zloty", "zlotys"), "€": ("euro", "euros"),
}  # fmt: skip
_ABBREVIATIONS = {
    True: {
        "CPU": "ce pe u", "GPU": "gie pe u", "RAM": "ram", "VRAM": "wu ram", "SSD": "es es de", "HDD": "ha de de",
        "FPS": "ef pe es", "HTTP": "ha te te pe", "HTTPS": "ha te te pe es", "API": "a pe i", "AI": "ej aj",
        "USB": "u es be", "URL": "u er el", "TTS": "te te es", "DND": "de en de", "MB": "megabajty", "GB": "gigabajty",
        "TB": "terabajty", "MHz": "megaherce", "GHz": "gigaherce",
    },
    False: {
        "CPU": "C P U", "GPU": "G P U", "RAM": "ram", "VRAM": "V ram", "SSD": "S S D", "HDD": "H D D",
        "FPS": "frames per second", "HTTP": "H T T P", "HTTPS": "H T T P S", "API": "A P I", "AI": "A I", "USB": "U S B",
        "URL": "U R L", "TTS": "T T S", "DND": "D N D", "MB": "megabytes", "GB": "gigabytes", "TB": "terabytes",
        "MHz": "megahertz", "GHz": "gigahertz",
    },
}  # fmt: skip

# -- patterns ----------------------------------------------------------------------------------------

_SPACES = " \u00a0\u202f"
_NUMBER = rf"(?:\d{{1,3}}(?:[{_SPACES}]\d{{3}})+(?!\d)|\d+)(?:[.,]\d+)?"
_NUMBER_EN = rf"(?:\d{{1,3}}(?:,\d{{3}})+(?![\d])|\d{{1,3}}(?:[{_SPACES}]\d{{3}})+(?!\d)|\d+)(?:\.\d+)?"
_SIGN = r"(?:(?<![\w.,)\]%°–-])[-−](?=\d))?"
_UNIT_NAMES = "|".join(sorted(map(re.escape, _PL_UNITS), key=len, reverse=True))
_QUANTITY = {
    polish: re.compile(rf"(?P<sign>{_SIGN})(?P<number>{number})[{_SPACES}]?(?P<unit>{_UNIT_NAMES})(?!\w)")
    for polish, number in ((True, _NUMBER), (False, _NUMBER_EN))
}
_PLAIN = {
    polish: re.compile(rf"(?P<sign>{_SIGN})(?P<number>{number})")
    for polish, number in ((True, _NUMBER), (False, _NUMBER_EN))
}
_MONEY_FIRST = re.compile(rf"([$€])({_NUMBER_EN})")
_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(\d{4})(?![\d.]*\d)")
_ISO_DATE = re.compile(r"(?<![\d-])(\d{4})-(\d{2})-(\d{2})(?![\d-])")
_TIME = re.compile(r"(?:(?P<before>[^\W\d_]+\.?)(?P<gap>\s+))?(?<![\d:.])(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)(?::(?P<s>[0-5]\d))?(?![\d:])")
_RISK = re.compile(r"\bR([0-4])\b")
_RISK_RANGE = re.compile(r"\bR([0-4])\s*[–—-]\s*R([0-4])\b")
_RANGE = re.compile(r"(?<=\d)(?:\s?[–—]\s?)(?=\d)")
_HYPHEN_RANGE = re.compile(r"(?<![\w.,-])(\d+)-(\d+)(?![\w-]|[.,]\d)")
_VERSION = re.compile(r"\b[vV](\d+(?:\.\d+)+)\b|(?<![\d.,])(\d+(?:\.\d+){2,})(?![\d])")
_NAMED_VERSION = re.compile(
    r"(?P<name>\b(?:wersj\w+|version|release|AETHER|Python|Windows|Node|React|Tauri|Gemini|Supertonic|Rust|TypeScript|SQLite)\s+)"
    r"(?P<number>\d+\.\d+)(?![\d.,]*\d)(?!\s?(?:" + _UNIT_NAMES + r")(?!\w))",
    re.IGNORECASE,
)
_QUOTED_PATH = re.compile(r"([\"„“'])((?:[A-Za-z]:|%\w+%|\\\\\w+)[\\/][^\"”“'\n]+)([\"”“'])")
_PATH = re.compile(
    r"(?<![\w/\\])(?:(?:[A-Za-z]:|%\w+%|~|\\\\[\w.$-]+)[\\/][^\s\"„”“<>|,;]*|(?:[\w.-]+\\){2,}[\w.-]*|"
    r"/(?:[\w.-]+/)+[\w.-]*|(?:[\w.-]+/){2,}[\w-]+\.[A-Za-z]\w{0,5})"
)
_FILE_NAME = re.compile(r"(?<![\w.])([\w-]*[^\W\d][\w-]*)\.(py|pyi|ts|tsx|js|jsx|json|md|txt|log|rs|toml|yaml|yml|css|html|exe|bat|cmd|sql|db|csv|pdf|png|jpg|zip)\b")
_HASH = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{12,}\b")


def _digits(text: str, words: Callable[..., str]) -> str:
    return " ".join(words(int(digit)) for digit in text)


def _number(raw: str, polish: bool, feminine: bool = False) -> tuple[str, int, bool]:
    """The words, the whole part and whether there is a fraction."""
    words = _polish if polish else _english
    text = re.sub(rf"[{_SPACES}]", "", raw)
    if not polish:
        text = text.replace(",", "")
    whole, _, fraction = text.replace(",", ".").partition(".")
    if len(whole) > _MAX_SPOKEN_DIGITS or (len(whole) > 1 and whole.startswith("0")):
        spoken = _digits(whole, words)
    else:
        spoken = words(int(whole), feminine and not fraction)
    if fraction:
        # "37,85" is read as a number, "3,0625" and all English fractions digit by digit.
        tail = words(int(fraction)) if polish and len(fraction) <= 2 and fraction[0] != "0" else _digits(fraction, words)
        spoken += f" {'przecinek' if polish else 'point'} {tail}"
    return spoken, int(whole), bool(fraction)


def _base_name(path: str) -> str:
    trimmed = path.rstrip(".,;:!?)\\/")
    return re.split(r"[\\/]", trimmed)[-1] or trimmed


def apply_pronunciations(text: str, pronunciations: Mapping[str, str]) -> str:
    """Whole words only, longest first, in one pass, so that one replacement is never changed by another."""
    known = {written.casefold(): spoken for written, spoken in pronunciations.items() if written.strip()}
    if not known:
        return text
    pattern = "|".join(re.escape(item) for item in sorted(known, key=len, reverse=True))
    return re.sub(rf"(?<!\w)(?:{pattern})(?!\w)", lambda match: known[match.group().casefold()], text, flags=re.IGNORECASE)


def normalize_for_speech(text: str, language: str = "pl", pronunciations: Mapping[str, str] | None = None) -> str:
    """The sentence as it should be heard. An empty result means that there is nothing to change."""
    polish = language != "en"
    words = _polish if polish else _english
    minus, dot, to = ("minus", "kropka", "do") if polish else ("minus", "point", "to")

    def signed(match: re.Match[str], spoken: str) -> str:
        return f"{minus} {spoken}" if match["sign"] else spoken

    def quantity(match: re.Match[str]) -> str:
        unit = match["unit"]
        if polish:
            found = _PL_UNITS[unit]
            spoken, whole, fraction = _number(match["number"], True, found.feminine)
            name = found.part if fraction else found.forms[_plural(whole)]
        else:
            spoken, whole, fraction = _number(match["number"], False)
            name = _EN_UNITS[unit][0 if whole == 1 and not fraction else 1]
        return signed(match, f"{spoken} {name}")

    def version(match: re.Match[str]) -> str:
        return f" {dot} ".join(words(int(part)) for part in (match[1] or match[2]).split("."))

    def path(match: re.Match[str]) -> str:
        raw = match.group()
        return _base_name(raw) + raw[len(raw.rstrip(".,;:!?)")):]

    def time(match: re.Match[str]) -> str:
        second = int(match["s"]) if match["s"] else None
        before = match["before"] or ""
        return f"{before}{match['gap'] or ''}{_clock(before, int(match['h']), int(match['m']), second, polish)}"

    def date(match: re.Match[str], day: int, month: int, year: int) -> str:
        return _date(int(match[day]), int(match[month]), int(match[year]), polish) or match.group()

    out = apply_pronunciations(sanitize_text_for_tts(text), pronunciations or {})
    out = _QUOTED_PATH.sub(lambda match: _base_name(match[2]), out)
    out = _PATH.sub(path, out)
    out = _FILE_NAME.sub(lambda match: f"{re.sub(r'[_-]+', ' ', match[1])} {'kropka' if polish else 'dot'} {match[2]}", out)
    out = _HASH.sub("identyfikator" if polish else "identifier", out)
    out = _DATE.sub(lambda match: date(match, 1, 2, 3), out)
    out = _ISO_DATE.sub(lambda match: date(match, 3, 2, 1), out)
    out = _TIME.sub(time, out)
    risk = "er" if polish else "R"
    out = _RISK_RANGE.sub(lambda match: f"{risk} {words(int(match[1]))} {to} {risk} {words(int(match[2]))}", out)
    out = _RISK.sub(lambda match: f"{risk} {words(int(match[1]))}", out)
    out = _NAMED_VERSION.sub(
        lambda match: match["name"] + f" {dot} ".join(words(int(part)) for part in match["number"].split(".")), out
    )
    out = _VERSION.sub(version, out)
    out = _HYPHEN_RANGE.sub(rf"\1 {to} \2", _RANGE.sub(f" {to} ", out))
    out = _MONEY_FIRST.sub(r"\2 \1", out)
    out = _QUANTITY[polish].sub(quantity, out)
    out = re.sub(
        r"(?<!\w)(?:" + "|".join(sorted(_ABBREVIATIONS[polish], key=len, reverse=True)) + r")(?!\w)",
        lambda match: _ABBREVIATIONS[polish][match.group()], out,
    )  # fmt: skip

    def plain(match: re.Match[str]) -> str:
        start, end, whole = match.start(), match.end(), match.string
        left = " " if start and whole[start - 1].isalpha() else ""
        right = " " if end < len(whole) and whole[end].isalpha() else ""
        return left + signed(match, _number(match["number"], polish)[0]) + right

    out = _PLAIN[polish].sub(plain, out).replace("→", ",").replace("_", " ")
    out = re.sub(r"(?<!\w)#+\s*", "", out)
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def checked_pronunciations(raw: Mapping[str, str]) -> dict[str, str]:
    """Trim and check the user's own map; the message of ``ValueError`` is shown in Settings."""
    clean: dict[str, str] = {}
    for written, spoken in raw.items():
        written, spoken = " ".join(str(written).split()), " ".join(str(spoken).split())
        if not written and not spoken:
            continue
        if not written or not spoken:
            raise ValueError("Uzupełnij zapis i wymowę w każdym wierszu mapy.")
        if len(written) > MAX_PATTERN_CHARS or len(spoken) > MAX_SPOKEN_CHARS:
            raise ValueError("Zapis może mieć do 40 znaków, a wymowa do 80 znaków.")
        if written.casefold() in {item.casefold() for item in clean}:
            raise ValueError(f"Zapis „{written}” jest w mapie więcej niż raz.")
        clean[written] = spoken
    if len(clean) > MAX_PRONUNCIATIONS:
        raise ValueError("Mapa wymowy może mieć do 100 wpisów.")
    return clean
