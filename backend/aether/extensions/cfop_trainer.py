"""Data and camera of the CFOP trainer (`cfop-trainer.aext`): times, the pool of last layer scrambles, hand positions.

The page of the extension draws everything itself. It reaches this module only through the host bridge, so it can
neither open the database nor the camera on its own.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import random
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from aether.camera.adapter import CameraFrame, CaptureConfig
from aether.camera.gestures import palm_center
from aether.camera.models import CameraMode
from aether.camera.pipeline import MODE_LABELS, CameraPipeline
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.host.cube import DNF, average, best_average, show

EXTENSION_ID = "cfop-trainer"
CAMERA_MODE: CameraMode = "cfop_trainer"
MAX_SCRAMBLES = 1000
MAX_MOVES = 60
MAX_SOLVES = 1000  # of one session; statistics are counted from these
_SHOWN_SOLVES = 100
# The page asks for every next picture. When it stops asking, the camera goes off by itself.
_ABANDONED_AFTER_SECONDS = 2.5

_MOVE = re.compile(r"(?:[UDLRFB]w?|[udlrfbMESxyz])(?:2|')?")
_NUMBERING = re.compile(r"^\s*\d+\s*[.):]\s*")

TrainerMode = Literal["ll", "full"]
Penalty = Literal["none", "+2", "dnf"]


class TrainerError(ValueError):
    """The request cannot be done; the message is shown to the user."""


# --- requests from the page ----------------------------------------------------------------------


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoadOp(_Op):
    op: Literal["load"]
    mode: TrainerMode


class SaveOp(_Op):
    op: Literal["save"]
    mode: TrainerMode
    centiseconds: int = Field(..., ge=1, le=360_000)
    penalty: Penalty = "none"
    scramble: str = Field(..., min_length=1, max_length=400)
    # Times from the start at which cross, F2L and OLL were finished.
    splits: list[Annotated[int, Field(ge=0, le=360_000)]] = Field(default_factory=list, max_length=3)


class PenaltyOp(_Op):
    op: Literal["penalty"]
    id: int
    penalty: Penalty


class DeleteOp(_Op):
    op: Literal["delete"]
    id: int


class NewSessionOp(_Op):
    op: Literal["new_session"]
    mode: TrainerMode


class DrawOp(_Op):
    op: Literal["draw"]
    order: Literal["random", "listed"] = "random"
    starred_only: bool = False


class StarOp(_Op):
    op: Literal["star"]
    id: int
    starred: bool


class ImportOp(_Op):
    op: Literal["import"]
    text: str = Field(..., min_length=1, max_length=300_000)


class ExportOp(_Op):
    op: Literal["export"]
    format: Literal["csv", "json"]


class TrainerArgs(BaseModel):
    """Arguments of the ``cfop_data`` action."""

    model_config = ConfigDict(extra="forbid")

    request: LoadOp | SaveOp | PenaltyOp | DeleteOp | NewSessionOp | DrawOp | StarOp | ImportOp | ExportOp = Field(
        ..., discriminator="op"
    )


class CameraArgs(BaseModel):
    """Arguments of the ``camera`` action."""

    model_config = ConfigDict(extra="forbid")

    op: Literal["status", "start", "frame", "stop"]
    camera_index: int | None = Field(default=None, ge=0, le=16)
    hands: bool = True
    after: int = Field(default=0, ge=0)


# --- scrambles -----------------------------------------------------------------------------------


def normalize_scramble(line: str) -> str | None:
    """One scramble with single spaces, or None when something in the line is not a move."""
    text = _NUMBERING.sub("", line).translate(str.maketrans({"’": "'", "‘": "'", "`": "'", "′": "'", "(": " ", ")": " "}))
    moves = text.replace("2'", "2").split()
    if not 1 <= len(moves) <= MAX_MOVES or not all(_MOVE.fullmatch(move) for move in moves):
        return None
    return " ".join(moves)


def parse_scrambles(text: str) -> tuple[list[str], list[int]]:
    """Unique scrambles in their order, and the numbers of rejected lines.

    Accepts one scramble per line (numbering such as ``12.`` is ignored), or JSON: a list of texts, also under
    the key ``scrambles``.
    """
    text = text.lstrip("\ufeff")
    lines: list[Any] = text.splitlines()
    if text.lstrip()[:1] in {"[", "{"}:
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise TrainerError("To nie jest poprawny plik JSON.") from exc
        lines = data.get("scrambles") if isinstance(data, dict) else data
        if not isinstance(lines, list):
            raise TrainerError("Plik JSON musi zawierać listę scrambli.")
    found: dict[str, None] = {}
    rejected = []
    for number, line in enumerate(lines, start=1):
        if isinstance(line, str) and (not line.strip() or line.lstrip().startswith("#")):
            continue
        scramble = normalize_scramble(line) if isinstance(line, str) else None
        if scramble is None:
            rejected.append(number)
        else:
            found.setdefault(scramble)
    if not found:
        raise TrainerError("Nie znaleziono żadnego poprawnego scramble'a.")
    if len(found) > MAX_SCRAMBLES:
        raise TrainerError(f"Pula może mieć najwyżej {MAX_SCRAMBLES} scrambli.")
    return list(found), rejected


# --- times and the pool --------------------------------------------------------------------------


def _value(row: Any) -> float:
    return DNF if row["penalty"] == "dnf" else row["centiseconds"] + 200 * (row["penalty"] == "+2")


def _mean(times: list[float]) -> float | None:
    finished = [value for value in times if value != DNF]
    return sum(finished) / len(finished) if finished else None


class CfopTrainerService:
    def __init__(
        self,
        store: SQLiteStore,
        *,
        clock: Callable[[], float] = time.time,
        choose: Callable[[list[int]], int] = random.choice,
    ) -> None:
        self._store = store
        self._clock = clock
        self._choose = choose

    def handle(self, args: TrainerArgs) -> dict[str, Any]:
        match args.request:
            case LoadOp(mode=mode):
                return {"session": self.session(mode), "pool": self.pool()}
            case SaveOp() as solve:
                return self._save(solve)
            case PenaltyOp() as change:
                return self._change(change.id, "UPDATE trainer_solves SET penalty = ? WHERE id = ?;", change.penalty)
            case DeleteOp() as change:
                return self._change(change.id, "DELETE FROM trainer_solves WHERE id = ?;")
            case NewSessionOp(mode=mode):
                with self._store.transaction() as conn:
                    conn.execute("UPDATE trainer_solves SET in_session = 0 WHERE mode = ?;", (mode,))
                return {"session": self.session(mode)}
            case DrawOp() as draw:
                return {"new_round": self._draw(draw.order, draw.starred_only), "pool": self.pool()}
            case StarOp() as star:
                with self._store.transaction() as conn:
                    conn.execute("UPDATE trainer_scrambles SET starred = ? WHERE id = ?;", (star.starred, star.id))
                return {"pool": self.pool()}
            case ImportOp(text=text):
                return self._import(text)
            case ExportOp(format=kind):
                return self.export(kind)

    def session(self, mode: TrainerMode) -> dict[str, Any]:
        with self._store.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM trainer_solves WHERE mode = ? AND in_session = 1 ORDER BY id DESC LIMIT ?;",
                (mode, MAX_SOLVES),
            ).fetchall()[::-1]
            record = conn.execute(
                "SELECT MIN(centiseconds + CASE penalty WHEN '+2' THEN 200 ELSE 0 END) AS best "
                "FROM trainer_solves WHERE mode = ? AND penalty != 'dnf';",
                (mode,),
            ).fetchone()["best"]
        times = [_value(row) for row in rows]
        ao12 = average(times, 12)
        return {
            "mode": mode,
            "count": len(times),
            "best": show(min(times, default=None)),
            "record": show(record),
            "mean": show(_mean(times)),
            **{f"ao{size}": show(average(times, size)) for size in (5, 12, 50)},
            **{f"best_ao{size}": show(best_average(times, size)) for size in (5, 12, 50)},
            # For the chart, in centiseconds; None when there is no such time.
            "ao12_value": None if ao12 == DNF else ao12,
            "solves": [
                {
                    "id": row["id"], "number": number, "time": show(value), "value": None if value == DNF else value,
                    "penalty": row["penalty"],
                    "scramble": row["scramble"], "splits": json.loads(row["splits"]), "centiseconds": row["centiseconds"],
                }
                for number, (row, value) in enumerate(zip(rows, times, strict=True), start=1)
            ][::-1][:_SHOWN_SOLVES],
        }  # fmt: skip

    def _save(self, solve: SaveOp) -> dict[str, Any]:
        scramble = normalize_scramble(solve.scramble)
        if scramble is None:
            raise TrainerError("Nieprawidłowy scramble.")
        with self._store.transaction() as conn:
            conn.execute(
                "INSERT INTO trainer_solves (mode, centiseconds, penalty, scramble, splits, solved_at) VALUES (?, ?, ?, ?, ?, ?);",
                (solve.mode, solve.centiseconds, solve.penalty, scramble, json.dumps(solve.splits), self._clock()),
            )
        return {"session": self.session(solve.mode)}

    def _change(self, solve_id: int, sql: str, *values: Any) -> dict[str, Any]:
        with self._store.transaction() as conn:
            row = conn.execute("SELECT mode FROM trainer_solves WHERE id = ?;", (solve_id,)).fetchone()
            if row is None:
                raise TrainerError("Tego ułożenia już nie ma.")
            conn.execute(sql, (*values, solve_id))
        return {"session": self.session(row["mode"])}

    def pool(self) -> dict[str, Any]:
        with self._store.transaction() as conn:
            rows = conn.execute("SELECT * FROM trainer_scrambles ORDER BY id;").fetchall()
        items = [
            {"id": row["id"], "number": number, "scramble": row["scramble"], "starred": bool(row["starred"]),
             "used": bool(row["used"])}
            for number, row in enumerate(rows, start=1)
        ]  # fmt: skip
        current = next((item for item, row in zip(items, rows, strict=True) if row["is_current"]), None)
        return {"items": items, "current": current, "used": sum(item["used"] for item in items)}

    def _draw(self, order: str, starred_only: bool) -> bool:
        """Next scramble that was not shown yet; after the whole pool a new round starts. True when it did."""
        among = "starred = 1" if starred_only else "1 = 1"
        with self._store.transaction() as conn:
            everything = [row["id"] for row in conn.execute(f"SELECT id FROM trainer_scrambles WHERE {among} ORDER BY id;")]
            if not everything:
                raise TrainerError("Nie ma scrambli oznaczonych gwiazdką." if starred_only else "Pula LL jest pusta.")
            left = [
                row["id"]
                for row in conn.execute(f"SELECT id FROM trainer_scrambles WHERE used = 0 AND {among} ORDER BY id;")
            ]
            new_round = not left
            if new_round:
                conn.execute(f"UPDATE trainer_scrambles SET used = 0 WHERE {among};")
                last = conn.execute("SELECT id FROM trainer_scrambles WHERE is_current = 1;").fetchone()
                left = [item for item in everything if last is None or item != last["id"]] or everything
                if order == "listed":
                    left = everything
            chosen = left[0] if order == "listed" else self._choose(left)
            conn.execute("UPDATE trainer_scrambles SET is_current = 0 WHERE is_current = 1;")
            conn.execute("UPDATE trainer_scrambles SET used = 1, is_current = 1 WHERE id = ?;", (chosen,))
        return new_round

    def _import(self, text: str) -> dict[str, Any]:
        """Replace the pool. Scrambles that were already in it keep their star."""
        scrambles, rejected = parse_scrambles(text)
        with self._store.transaction() as conn:
            starred = {row["scramble"] for row in conn.execute("SELECT scramble FROM trainer_scrambles WHERE starred = 1;")}
            conn.execute("DELETE FROM trainer_scrambles;")
            conn.executemany(
                "INSERT INTO trainer_scrambles (scramble, starred) VALUES (?, ?);",
                [(scramble, scramble in starred) for scramble in scrambles],
            )
        return {"imported": len(scrambles), "rejected": rejected[:20], "pool": self.pool()}

    def export(self, kind: Literal["csv", "json"]) -> dict[str, Any]:
        """Every saved solve of both modes, also from earlier sessions."""
        with self._store.transaction() as conn:
            rows = conn.execute("SELECT * FROM trainer_solves ORDER BY id;").fetchall()
        if not rows:
            raise TrainerError("Nie ma jeszcze żadnych czasów do zapisania.")
        solves = [
            {
                "mode": row["mode"], "seconds": row["centiseconds"] / 100, "penalty": row["penalty"],
                "result": show(_value(row)), "scramble": row["scramble"],
                "splits_seconds": [value / 100 for value in json.loads(row["splits"])],
                "solved_at": datetime.fromtimestamp(row["solved_at"], UTC).isoformat(timespec="seconds"),
            }
            for row in rows
        ]  # fmt: skip
        if kind == "json":
            content = json.dumps({"extension": EXTENSION_ID, "solves": solves}, ensure_ascii=False, indent=2)
        else:
            out = io.StringIO()
            writer = csv.DictWriter(out, fieldnames=list(solves[0]), lineterminator="\r\n")
            writer.writeheader()
            writer.writerows(solve | {"splits_seconds": " ".join(map(str, solve["splits_seconds"]))} for solve in solves)
            content = out.getvalue()
        return {"filename": f"cfop-trainer-{datetime.now():%Y-%m-%d}.{kind}", "content": content}


def delete_trainer_data(store: SQLiteStore) -> None:
    """Called when the extension is removed together with its data."""
    with store.transaction() as conn:
        conn.execute("DELETE FROM trainer_solves;")
        conn.execute("DELETE FROM trainer_scrambles;")


# --- camera --------------------------------------------------------------------------------------


class TrainerCamera:
    """Preview pictures and palm positions. The device itself belongs to the CameraPipeline, as does the Kill-Switch."""

    def __init__(self, pipeline: CameraPipeline) -> None:
        self._pipeline = pipeline
        self._frame_ready = threading.Condition()
        self._frame: dict[str, Any] | None = None
        self._seq = 0

    def handle(self, args: CameraArgs) -> dict[str, Any]:
        if args.op == "frame":
            return self._next_frame(args.after)
        notice = None
        if args.op == "stop":
            self._pipeline.stop(CAMERA_MODE)
        elif args.op == "start":
            if args.camera_index is not None:
                self._pipeline.set_camera_index(args.camera_index)
            result = self._pipeline.start(
                CAMERA_MODE,
                CaptureConfig(
                    camera_index=self._pipeline.get_camera_index(), fps=24, num_hands=2 if args.hands else 0, preview=True
                ),
                self._publish,
                on_end=self._clear,
                abandoned_after=_ABANDONED_AFTER_SECONDS,
            )
            if result.switched_from:
                notice = f"Wyłączono {MODE_LABELS[result.switched_from]} — kamerę przejął Trener CFOP."
        return {
            "running": self._pipeline.is_running(CAMERA_MODE),
            "error": self._pipeline.error(CAMERA_MODE),
            "notice": notice,
            "camera_index": self._pipeline.get_camera_index(),
            "cameras": [camera.model_dump() for camera in self._pipeline.list_cameras()],
        }

    def _publish(self, frame: CameraFrame) -> None:
        packet = {
            "jpeg": base64.b64encode(frame.jpeg).decode("ascii") if frame.jpeg else None,
            "hands": [
                [round(value, 4) for value in palm_center(hand.landmarks)]
                for hand in frame.hands
                if len(hand.landmarks) == 21
            ],
        }
        with self._frame_ready:
            self._seq += 1
            self._frame = {"seq": self._seq, **packet}
            self._frame_ready.notify_all()

    def _clear(self) -> None:
        with self._frame_ready:
            self._frame = None
            self._frame_ready.notify_all()

    def _next_frame(self, after: int, *, timeout: float = 1.0) -> dict[str, Any]:
        self._pipeline.touch(CAMERA_MODE)
        with self._frame_ready:
            self._frame_ready.wait_for(
                lambda: (self._frame is not None and self._frame["seq"] != after)
                or not self._pipeline.is_running(CAMERA_MODE),
                timeout,
            )
            frame = self._frame if self._frame is not None and self._frame["seq"] != after else None
        running = self._pipeline.is_running(CAMERA_MODE)
        return {
            "running": running,
            "error": None if running else self._pipeline.error(CAMERA_MODE),
            "frame": frame if running else None,
        }
