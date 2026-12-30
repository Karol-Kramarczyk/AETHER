"""QR codes (model 2, byte mode) and EAN-13 barcodes computed locally, without any library."""

from __future__ import annotations

from typing import Any

from aether_plugin_sdk import AetherPlugin, Param, host_request

plugin = AetherPlugin(
    id="qr-barcode-lab",
    name="Kody QR i EAN",
    description="Tworzy kody QR (tekst, adres, vCard, Wi-Fi) i EAN-13 całkowicie lokalnie. Hasło Wi-Fi jest tylko w pamięci i nie jest zapisywane.",
    author="AETHER",
    risk_level="R0",
    capabilities=["pure_computation", "local_storage"],
    category="productivity",
    icon="qr",
    host_services=["qr.save"],
)

MAX_BYTES = 1000
LEVELS = {"L": (1, 0), "M": (0, 1), "Q": (3, 2), "H": (2, 3)}  # level: (format bits, table row)
ECC_PER_BLOCK = (
    (7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
    (10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28),
    (13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
    (17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28, 30, 24, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
)  # fmt: skip
BLOCKS = (
    (1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25),
    (1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49),
    (1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68),
    (1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25, 25, 34, 30, 32, 35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81),
)  # fmt: skip
MASKS = (
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
)


def raw_modules(version: int) -> int:
    """Modules left for data and error correction."""
    count = (16 * version + 128) * version + 64
    if version >= 2:
        aligned = version // 7 + 2
        count -= (25 * aligned - 10) * aligned - 55
        if version >= 7:
            count -= 36
    return count


def data_codewords(version: int, row: int) -> int:
    return raw_modules(version) // 8 - ECC_PER_BLOCK[row][version - 1] * BLOCKS[row][version - 1]


def multiply(x: int, y: int) -> int:
    """Product in GF(2^8) with the polynomial 0x11D."""
    product = 0
    for bit in range(7, -1, -1):
        product = (product << 1) ^ ((product >> 7) * 0x11D)
        product ^= ((y >> bit) & 1) * x
    return product


def divisor(degree: int) -> list[int]:
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for at in range(degree):
            result[at] = multiply(result[at], root)
            if at + 1 < degree:
                result[at] ^= result[at + 1]
        root = multiply(root, 2)
    return result


def remainder(data: list[int], by: list[int]) -> list[int]:
    result = [0] * len(by)
    for value in data:
        factor = value ^ result.pop(0)
        result.append(0)
        if factor:
            result = [old ^ multiply(coefficient, factor) for old, coefficient in zip(result, by)]
    return result


def codewords(data: bytes, level: str) -> tuple[int, list[int]]:
    """(version, interleaved data and error correction)."""
    row = LEVELS[level][1]
    for version in range(1, 41):
        length_bits = 8 if version < 10 else 16
        capacity = data_codewords(version, row) * 8
        if 4 + length_bits + 8 * len(data) <= capacity:
            break
    else:
        raise ValueError("Treść nie mieści się w kodzie QR. Skróć ją albo wybierz niższą korekcję błędów.")
    bits = f"0100{len(data):0{length_bits}b}" + "".join(f"{value:08b}" for value in data)
    bits += "0" * min(4, capacity - len(bits))
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[at : at + 8], 2) for at in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < capacity // 8:
        words.append(pad)
        pad ^= 0xEC ^ 0x11

    count, ecc_length = BLOCKS[row][version - 1], ECC_PER_BLOCK[row][version - 1]
    total = raw_modules(version) // 8
    short, short_length = count - total % count, total // count
    by = divisor(ecc_length)
    blocks, at = [], 0
    for number in range(count):
        size = short_length - ecc_length + (0 if number < short else 1)
        part = words[at : at + size]
        at += size
        blocks.append((part, remainder(part, by)))
    result = []
    for position in range(short_length - ecc_length + 1):
        result += [part[position] for part, _ecc in blocks if position < len(part)]
    for position in range(ecc_length):
        result += [ecc[position] for _part, ecc in blocks]
    return version, result


def alignment(version: int) -> list[int]:
    if version == 1:
        return []
    count = version // 7 + 2
    step = (version * 8 + count * 3 + 5) // (count * 4 - 4) * 2
    return [6, *reversed([version * 4 + 10 - at * step for at in range(count - 1)])]


def bch(value: int, polynomial: int, degree: int) -> int:
    rest = value
    for _ in range(degree):
        rest = (rest << 1) ^ ((rest >> (degree - 1)) * polynomial)
    return value << degree | rest


def penalty(grid: list[list[int]]) -> int:
    size, score = len(grid), 0
    lines = ["".join(map(str, row)) for row in grid] + ["".join(map(str, column)) for column in zip(*grid)]
    for line in lines:
        for run in line.replace("01", "0 1").replace("10", "1 0").split():
            if len(run) >= 5:
                score += len(run) - 2
        padded = f"0000{line}0000"
        score += 40 * sum(
            padded.startswith("00001011101", at) or padded.startswith("10111010000", at) for at in range(len(padded))
        )
    for y in range(size - 1):
        row, below = grid[y], grid[y + 1]
        score += 3 * sum(row[x] == row[x + 1] == below[x] == below[x + 1] for x in range(size - 1))
    dark = sum(map(sum, grid))
    return score + 10 * (abs(dark * 20 - size * size * 10) // (size * size))


def qr_rows(text: str, level: str) -> tuple[int, list[str]]:
    data = text.encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ValueError(f"Kod może zawierać najwyżej {MAX_BYTES} bajtów.")
    version, words = codewords(data, level)
    size = version * 4 + 17
    grid = [[0] * size for _ in range(size)]
    fixed = [[False] * size for _ in range(size)]

    def put(x: int, y: int, dark: bool | int) -> None:
        if 0 <= x < size and 0 <= y < size:
            grid[y][x], fixed[y][x] = int(dark), True

    for at in range(size):
        put(6, at, at % 2 == 0)
        put(at, 6, at % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                put(cx + dx, cy + dy, max(abs(dx), abs(dy)) not in {2, 4})
    centres = alignment(version)
    corners = {(6, 6), (6, size - 7), (size - 7, 6)}
    for cx in centres:
        for cy in centres:
            if (cx, cy) not in corners:
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        put(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)
    if version >= 7:
        bits = bch(version, 0x1F25, 12)
        for at in range(18):
            a, b = size - 11 + at % 3, at // 3
            put(a, b, bits >> at & 1)
            put(b, a, bits >> at & 1)

    def put_format(mask: int) -> None:
        bits = bch(LEVELS[level][0] << 3 | mask, 0x537, 10) ^ 0x5412
        value = [bits >> at & 1 for at in range(15)]
        for at in range(6):
            put(8, at, value[at])
        put(8, 7, value[6])
        put(8, 8, value[7])
        put(7, 8, value[8])
        for at in range(9, 15):
            put(14 - at, 8, value[at])
        for at in range(8):
            put(size - 1 - at, 8, value[at])
        for at in range(8, 15):
            put(8, size - 15 + at, value[at])
        put(8, size - 8, 1)

    put_format(0)  # reserves the place before the data is laid out
    at, right = 0, size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for step in range(size):
            for x in (right, right - 1):
                y = size - 1 - step if (right + 1) & 2 == 0 else step
                if not fixed[y][x] and at < len(words) * 8:
                    grid[y][x] = words[at >> 3] >> (7 - (at & 7)) & 1
                    at += 1
        right -= 2

    def flip(mask: int) -> None:
        hit = MASKS[mask]
        for y in range(size):
            for x in range(size):
                if not fixed[y][x] and hit(x, y):
                    grid[y][x] ^= 1

    scores = []
    for mask in range(8):
        flip(mask)
        put_format(mask)
        scores.append(penalty(grid))
        flip(mask)
    best = scores.index(min(scores))
    flip(best)
    put_format(best)
    return version, ["".join(map(str, row)) for row in grid]


EAN_LEFT = ("0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011")
EAN_PARITY = ("LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL")


def ean13(text: str) -> tuple[str, str]:
    """(13 digits, bars); a missing check digit is added."""
    digits = text.replace(" ", "").replace("-", "")
    if not digits.isascii() or not digits.isdigit() or len(digits) not in {12, 13}:
        raise ValueError("Kod EAN-13 ma 12 cyfr (dopiszę kontrolną) albo 13.")
    check = -sum(int(digit) * (3 if at % 2 else 1) for at, digit in enumerate(digits[:12])) % 10
    if len(digits) == 13 and int(digits[12]) != check:
        raise ValueError(f"Cyfra kontrolna się nie zgadza: powinna być {check}.")
    digits = digits[:12] + str(check)
    flipped = [code.translate({48: "1", 49: "0"}) for code in EAN_LEFT]
    left = "".join(
        EAN_LEFT[int(digit)] if parity == "L" else flipped[int(digit)][::-1]
        for digit, parity in zip(digits[1:7], EAN_PARITY[int(digits[0])])
    )
    return digits, f"101{left}01010{''.join(flipped[int(digit)] for digit in digits[7:])}101"


def escaped(text: str, special: str) -> str:
    return "".join(f"\\{char}" if char in special else char for char in text.strip())


def draw(payload: str, code: str, level: str) -> dict[str, Any]:
    if code == "ean13":
        digits, bars = ean13(payload)
        return {"payload": digits, "rows": [bars], "summary": f"Kod EAN-13: {digits}."}
    version, rows = qr_rows(payload, level)
    return {"payload": payload, "rows": rows, "summary": f"Kod QR {len(rows)}×{len(rows)} (wersja {version}, korekcja {level})."}


LEVEL = Param("string", "Korekcja błędów", required=False, default="M", enum=("L", "M", "Q", "H"))


@plugin.tool(
    name="encode",
    title="Utwórz kod",
    short_description="Zamienia tekst lub adres na kod QR albo cyfry na kod EAN-13.",
    examples=["zrób kod qr z https://example.com"],
    tags=["qr", "kod", "ean"],
    params={
        "content": Param("string", "Treść"),
        "code": Param("string", "Rodzaj kodu", required=False, default="qr", enum=("qr", "ean13")),
        "level": LEVEL,
    },
    sample_args={"content": "https://example.com"},
)
def encode(content: str, code: str, level: str) -> dict[str, Any]:
    if not content.strip():
        raise ValueError("Podaj treść kodu.")
    return draw(content.strip(), code, level)


@plugin.tool(
    name="wifi",
    title="Kod do Wi-Fi",
    short_description="Tworzy kod QR sieci Wi-Fi. Hasło zostaje tylko w pamięci.",
    tags=["wifi", "qr", "sieć"],
    params={
        "ssid": Param("string", "Nazwa sieci"),
        "password": Param("string", "Hasło; puste = sieć otwarta", required=False, default=""),
        "security": Param("string", "Zabezpieczenie", required=False, default="WPA", enum=("WPA", "WEP")),
        "hidden": Param("boolean", "Sieć ukryta", required=False, default=False),
        "level": LEVEL,
    },
    sample_args={"ssid": "Dom"},
)
def wifi(ssid: str, password: str, security: str, hidden: bool, level: str) -> dict[str, Any]:
    if not ssid.strip():
        raise ValueError("Podaj nazwę sieci.")
    kind = security if password else "nopass"
    secret = f"P:{escaped(password, chr(92) + ';,:' + chr(34))};" if password else ""
    payload = f"WIFI:T:{kind};S:{escaped(ssid, chr(92) + ';,:' + chr(34))};{secret}{'H:true;' if hidden else ''};"
    result = draw(payload, "qr", level)
    # The text with the password is not repeated in the answer.
    return {"rows": result["rows"], "payload": "", "summary": f"Kod do sieci {ssid.strip()}. Hasło nie zostało zapisane."}


@plugin.tool(
    name="vcard",
    title="Wizytówka",
    short_description="Tworzy kod QR z wizytówką vCard.",
    tags=["vcard", "wizytówka", "qr"],
    params={
        "name": Param("string", "Imię i nazwisko"),
        "phone": Param("string", "Telefon", required=False, default=""),
        "email": Param("string", "E-mail", required=False, default=""),
        "organization": Param("string", "Firma", required=False, default=""),
        "url": Param("string", "Strona", required=False, default=""),
        "level": LEVEL,
    },
    sample_args={"name": "Jan Kowalski"},
)
def vcard(name: str, phone: str, email: str, organization: str, url: str, level: str) -> dict[str, Any]:
    if not name.strip():
        raise ValueError("Podaj imię i nazwisko.")
    first, _, last = name.strip().rpartition(" ")
    fields = [("N", f"{escaped(last, ',;')};{escaped(first, ',;')}"), ("FN", escaped(name, ",;"))]
    for key, value in (("TEL", phone), ("EMAIL", email), ("ORG", organization), ("URL", url)):
        if value.strip():
            fields.append((key, escaped(value, ",;") if key != "URL" else value.strip()))
    if any("\n" in value or "\r" in value for _key, value in fields):
        raise ValueError("Pola wizytówki muszą mieć jeden wiersz.")
    lines = ["BEGIN:VCARD", "VERSION:3.0", *(f"{key}:{value}" for key, value in fields), "END:VCARD"]
    return draw("\n".join(lines), "qr", level)


@plugin.tool(
    name="save",
    title="Zapisz kod do pliku",
    short_description="Zapisuje kod jako SVG i PNG w folderze roboczym AETHER-a. Kodów Wi-Fi z hasłem nie zapisuje.",
    tags=["zapisz", "png", "svg"],
    params={
        "content": Param("string", "Treść"),
        "code": Param("string", "Rodzaj kodu", required=False, default="qr", enum=("qr", "ean13")),
        "level": LEVEL,
    },
    sample_args={"content": "https://example.com"},
    risk_level="R1",
)
def save(content: str, code: str, level: str) -> dict[str, Any]:
    if content.strip().upper().startswith("WIFI:"):
        raise ValueError("Kod Wi-Fi zawiera hasło, więc nie jest zapisywany na dysku. Możesz go skopiować.")
    return host_request("qr.save", rows=encode(content, code, level)["rows"])


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
