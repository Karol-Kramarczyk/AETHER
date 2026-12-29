"""Offline unit and color conversion and a calculator built on the syntax tree (no evaluation of code)."""

from __future__ import annotations

import ast
import colorsys
import math
import operator
import re
from typing import Any

from aether_plugin_sdk import AetherPlugin, Param

plugin = AetherPlugin(
    id="unit-color-calc",
    name="Jednostki, kolory, kalkulator",
    description="Przelicza długość, masę, temperaturę, prędkość i dane, zamienia HEX, RGB i HSL oraz liczy wyrażenia. Bez sieci.",
    author="AETHER",
    risk_level="R0",
    category="dev",
    icon="calculator",
)

UNITS = {
    "długość": {"mm": 0.001, "cm": 0.01, "m": 1.0, "km": 1000.0, "in": 0.0254, "ft": 0.3048, "yd": 0.9144, "mi": 1609.344},
    "masa": {"mg": 1e-6, "g": 0.001, "dag": 0.01, "kg": 1.0, "t": 1000.0, "oz": 0.028349523125, "lb": 0.45359237},
    "prędkość": {"m/s": 1.0, "km/h": 1 / 3.6, "mph": 0.44704, "kn": 1852 / 3600},
    "dane": {
        "B": 1.0, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12, "KiB": 1024.0, "MiB": 1024.0**2, "GiB": 1024.0**3,
        "TiB": 1024.0**4,
    },
    "temperatura": {"C": 1.0, "F": 1.0, "K": 1.0},
}  # fmt: skip
ALIASES = {
    "cal": "in", "cale": "in", "cali": "in", '"': "in", "°c": "C", "°f": "F", "celsjusza": "C", "fahrenheita": "F",
    "metr": "m", "metry": "m", "metrów": "m", "kilogramy": "kg", "funty": "lb", "funtów": "lb", "mile": "mi", "mil": "mi",
}  # fmt: skip


def find_unit(raw: str) -> tuple[str, str]:
    name = raw.strip()
    name = ALIASES.get(name.lower(), name)
    for same in (lambda unit: unit == name, lambda unit: unit.lower() == name.lower()):
        for kind, units in UNITS.items():
            for unit in units:
                if same(unit):
                    return kind, unit
    raise ValueError(f"Nie znam jednostki „{raw[:20]}”.")


def show(value: float) -> str:
    return f"{value:.10g}".replace(".", ",")


def to_kelvin(value: float, unit: str) -> float:
    return {"C": value + 273.15, "F": (value - 32) * 5 / 9 + 273.15, "K": value}[unit]


@plugin.tool(
    name="convert_unit",
    title="Przelicz jednostki",
    short_description="Przelicza długość, masę, temperaturę, prędkość i rozmiar danych.",
    examples=["ile to 5 cali w mm", "przelicz 100 km/h na m/s"],
    tags=["jednostki", "przelicz", "cale", "milimetry", "temperatura", "gigabajty"],
    params={
        "value": Param("number", "Wartość"),
        "from_unit": Param("string", "Z jednostki, np. in, kg, C, km/h, GiB"),
        "to_unit": Param("string", "Na jednostkę, np. mm"),
    },
    sample_args={"value": 1, "from_unit": "in", "to_unit": "mm"},
)
def convert_unit(value: float, from_unit: str, to_unit: str) -> dict[str, Any]:
    if not math.isfinite(value):
        raise ValueError("Podaj zwykłą liczbę.")
    (kind, source), (other, target) = find_unit(from_unit), find_unit(to_unit)
    if kind != other:
        raise ValueError(f"Nie można przeliczyć: {source} to {kind}, a {target} to {other}.")
    if kind == "temperatura":
        kelvin = to_kelvin(value, source)
        if kelvin < -1e-9:
            raise ValueError("Ta temperatura jest niższa od zera absolutnego.")
        result = {"C": kelvin - 273.15, "F": (kelvin - 273.15) * 9 / 5 + 32, "K": kelvin}[target]
    else:
        result = value * UNITS[kind][source] / UNITS[kind][target]
    result = float(f"{result:.12g}")
    return {"result": result, "unit": target, "quantity": kind, "summary": f"{show(value)} {source} = {show(result)} {target}"}


def parse_color(raw: str) -> tuple[int, int, int]:
    text = raw.strip().lower()
    if match := re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{6})", text):
        digits = match[1] if len(match[1]) == 6 else "".join(char * 2 for char in match[1])
        return int(digits[:2], 16), int(digits[2:4], 16), int(digits[4:], 16)
    numbers = [float(item) for item in re.findall(r"\d+(?:\.\d+)?", text)]
    if text.startswith("hsl") and len(numbers) == 3 and max(numbers[1:]) <= 100:
        red, green, blue = colorsys.hls_to_rgb(numbers[0] % 360 / 360, numbers[2] / 100, numbers[1] / 100)
        return round(red * 255), round(green * 255), round(blue * 255)
    if (text.startswith("rgb") or re.fullmatch(r"[\d\s,.]+", text)) and len(numbers) == 3 and max(numbers) <= 255:
        return round(numbers[0]), round(numbers[1]), round(numbers[2])
    raise ValueError("Podaj kolor jako #7B3FE4, rgb(123, 63, 228) albo hsl(262, 75%, 57%).")


@plugin.tool(
    name="convert_color",
    title="Zamień kolor",
    short_description="Zamienia kolor między HEX, RGB i HSL.",
    examples=["zamień #7B3FE4 na rgb"],
    tags=["kolor", "hex", "rgb", "hsl"],
    params={"color": Param("string", "Kolor w HEX, RGB albo HSL")},
    sample_args={"color": "#7B3FE4"},
)
def convert_color(color: str) -> dict[str, Any]:
    red, green, blue = parse_color(color[:60])
    hue, light, saturation = colorsys.rgb_to_hls(red / 255, green / 255, blue / 255)
    formats = {
        "hex": f"#{red:02X}{green:02X}{blue:02X}", "rgb": f"rgb({red}, {green}, {blue})",
        "hsl": f"hsl({round(hue * 360) % 360}, {round(saturation * 100)}%, {round(light * 100)}%)",
    }  # fmt: skip
    return {**formats, "summary": f"{formats['hex']} = {formats['rgb']} = {formats['hsl']}"}


BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}  # fmt: skip
FUNCTIONS = {
    "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "ln": math.log, "log": math.log10, "abs": abs,
    "round": round, "floor": math.floor, "ceil": math.ceil,
}  # fmt: skip
CONSTANTS = {"pi": math.pi, "e": math.e}


def power(base: float, exponent: float) -> float:
    if abs(exponent) > 1000 or (base and abs(exponent) * abs(math.log10(abs(base))) > 300):
        raise ValueError("Wynik potęgowania jest za duży.")
    result = base**exponent
    if isinstance(result, complex):
        raise ValueError("Ten wynik nie jest liczbą rzeczywistą.")
    return result


def value_of(node: ast.AST) -> float:
    """Only numbers, listed operators, functions and constants; every other kind of node is refused."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        if abs(node.value) > 1e300:
            raise ValueError("Liczba jest za duża.")
        return node.value
    if isinstance(node, ast.BinOp):
        left, right = value_of(node.left), value_of(node.right)
        result = power(left, right) if isinstance(node.op, ast.Pow) else None
        if result is None:
            if type(node.op) not in BINARY:
                raise ValueError("Tego działania nie obsługuję.")
            result = BINARY[type(node.op)](left, right)
        if abs(result) > 1e300:
            raise ValueError("Wynik jest za duży.")
        return result
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        inner = value_of(node.operand)
        return -inner if isinstance(node.op, ast.USub) else inner
    if isinstance(node, ast.Name) and node.id in CONSTANTS:
        return CONSTANTS[node.id]
    if (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS
        and len(node.args) == 1 and not node.keywords
    ):  # fmt: skip
        return FUNCTIONS[node.func.id](value_of(node.args[0]))
    raise ValueError("Dozwolone są liczby, + - * / % ^, nawiasy oraz sqrt, sin, cos, tan, ln, log, abs, round.")


@plugin.tool(
    name="calculate",
    title="Kalkulator",
    short_description="Liczy wyrażenie matematyczne; nie uruchamia żadnego kodu.",
    examples=["policz (12+8)*3", "ile to 15% z 240"],
    tags=["policz", "kalkulator", "oblicz", "procent", "matematyka"],
    params={"expression": Param("string", "Wyrażenie, np. (12 + 8) * 3")},
    sample_args={"expression": "(12 + 8) * 3"},
)
def calculate(expression: str) -> dict[str, Any]:
    if not expression.strip() or len(expression) > 200:
        raise ValueError("Wyrażenie musi mieć od 1 do 200 znaków.")
    text = expression.strip().rstrip("=?").lower()
    text = re.sub(r"(\d+(?:[.,]\d+)?)\s*%\s*z\s+", r"\1/100*", text)
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)
    text = text.replace("^", "**").replace("×", "*").replace("·", "*").replace("÷", "/").replace("−", "-")
    try:
        result = value_of(ast.parse(text, mode="eval").body)
    except ZeroDivisionError as exc:
        raise ValueError("Nie można dzielić przez zero.") from exc
    except (SyntaxError, RecursionError, OverflowError, MemoryError) as exc:
        raise ValueError("Nie rozumiem tego wyrażenia.") from exc
    result = float(f"{result:.12g}")
    result = int(result) if result.is_integer() and abs(result) < 1e15 else result
    return {"result": result, "summary": f"{expression.strip()} = {show(result) if isinstance(result, float) else result}"}


def run_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    return plugin.run(tool_name, args)
