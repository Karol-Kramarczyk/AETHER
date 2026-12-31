"""Timers that can be paused, Pomodoro rounds and one report about everything that ended while AETHER was off."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from aether.core.reminders import ReminderService
from aether.core.tasks.computer_commands import fold

# Text of a timer without a name; it is what is said when the timer ends.
UNNAMED = "Czas minął"
MAX_LISTED_OVERDUE = 5


class Cycle(BaseModel):
    """One phase of a Pomodoro together with everything needed to start the next one after a restart."""

    model_config = ConfigDict(extra="ignore")

    phase: str = "work"
    round: int = 1
    rounds: int = Field(default=4, ge=1, le=12)
    work_minutes: int = Field(default=25, ge=1, le=180)
    break_minutes: int = Field(default=5, ge=1, le=60)
    label: str = ""
    dnd: bool = False
    dnd_before: bool = False


def _next(cycle: Cycle) -> Cycle | None:
    if cycle.phase == "break":
        return cycle.model_copy(update={"phase": "work", "round": cycle.round + 1})
    return cycle.model_copy(update={"phase": "break"}) if cycle.round < cycle.rounds else None


def _name(item: dict[str, Any], english: bool) -> str:
    if item["kind"] == "pomodoro":
        label = (item.get("cycle") or {}).get("label")
        return f"Pomodoro: {label}" if label else "Pomodoro"
    if item["text"] == UNNAMED:
        return "Timer"
    return str(item["text"])


def announcement(item: dict[str, Any], *, english: bool = False) -> str:
    """What is said and written down when a timer, a reminder or a Pomodoro phase ends."""
    if item["kind"] == "reminder":
        return f"{'Reminder' if english else 'Przypomnienie'}: {item['text']}"
    if item["kind"] != "pomodoro":
        ended = "Time elapsed." if english else "Czas minął."
        return ended if item["text"] == UNNAMED else f"{ended} Timer: {item['text']}."
    cycle = Cycle.model_validate(item["cycle"])
    following = _next(cycle)
    if following is None:
        return f"Pomodoro complete. Rounds: {cycle.rounds}." if english else f"Pomodoro ukończone. Rundy: {cycle.rounds}."
    if following.phase == "break":
        return (
            f"Round {cycle.round} of {cycle.rounds} complete. Break: {cycle.break_minutes} min."
            if english
            else f"Runda {cycle.round} z {cycle.rounds} ukończona. Przerwa: {cycle.break_minutes} min."
        )
    return (
        f"Break over. Round {following.round} of {cycle.rounds}: {cycle.work_minutes} min."
        if english
        else f"Koniec przerwy. Runda {following.round} z {cycle.rounds}: {cycle.work_minutes} min."
    )


def overdue_report(items: list[dict[str, Any]], *, english: bool = False) -> str:
    """One sentence instead of a series of alarms for terms that passed while AETHER was off."""
    shown = [
        f"{_name(item, english)}, {datetime.fromtimestamp(item['due_at']):%H:%M}" for item in items[:MAX_LISTED_OVERDUE]
    ]
    rest = len(items) - len(shown)
    more = f" +{rest}." if rest > 0 else ""
    return f"{'Overdue' if english else 'Zaległe terminy'}: {len(items)}. {'. '.join(shown)}.{more}"


class TimerService(ReminderService):
    """Everything is kept in SQLite, so a timer, a pause and the current Pomodoro round survive a restart."""

    def __init__(self, *args: Any, **options: Any) -> None:
        super().__init__(*args, **options)
        self.on_overdue: Callable[[list[dict[str, Any]]], None] = lambda _items: None
        # AETHER's own "Do not disturb", as switched by hand.
        self.read_dnd: Callable[[], bool] = lambda: False
        self.set_dnd: Callable[[bool], None] = lambda _enabled: None

    def paused(self) -> list[dict[str, Any]]:
        return self._store.list_reminders("paused")

    def running(self) -> list[dict[str, Any]]:
        """Active and paused, with the seconds that are left."""
        now = self._clock()
        items = [{**item, "remaining": max(0.0, item["due_at"] - now), "paused": False} for item in self.active()]
        return items + [{**item, "remaining": item["paused_left"] or 0.0, "paused": True} for item in self.paused()]

    def find(self, name: str) -> list[dict[str, Any]]:
        wanted = fold(name)
        return [item for item in self.running() if wanted and wanted in fold(_name(item, False))]

    # -- Pomodoro ----------------------------------------------------------------------------

    def start_pomodoro(self, cycle: Cycle) -> dict[str, Any]:
        if any(item["kind"] == "pomodoro" for item in self.running()):
            raise ValueError("Pomodoro już trwa.")
        first = cycle.model_copy(update={"phase": "work", "round": 1, "dnd_before": cycle.dnd and self.read_dnd()})
        item = self._start_phase(first)
        if first.dnd:
            self.set_dnd(True)
        return item

    def _start_phase(self, cycle: Cycle) -> dict[str, Any]:
        minutes = cycle.work_minutes if cycle.phase == "work" else cycle.break_minutes
        text = f"Pomodoro: {cycle.label}" if cycle.label else "Pomodoro"
        return self.create("pomodoro", text, self._clock() + minutes * 60, cycle=cycle.model_dump())

    def _calm_down(self, item: dict[str, Any]) -> None:
        """Give back the "Do not disturb" from before the round."""
        cycle = Cycle.model_validate(item.get("cycle") or {})
        if item["kind"] == "pomodoro" and cycle.dnd and cycle.phase == "work":
            self.set_dnd(cycle.dnd_before)

    def _advance(self, item: dict[str, Any]) -> None:
        self._calm_down(item)
        following = _next(Cycle.model_validate(item["cycle"]))
        if following is not None:
            # The next phase already shows what is going on, so this one leaves no card to confirm.
            self.dismiss(item["id"])
            self._start_phase(following)
        self.on_due(item)  # before the next round brings "Do not disturb" back
        if following is not None and following.dnd and following.phase == "work":
            self.set_dnd(True)

    def deliver(self, fired: list[dict[str, Any]]) -> None:
        overdue = [item for item in fired if item["late"]]
        for item in overdue:
            self._calm_down(item)  # rounds are not made up for: the Pomodoro ends here
        if overdue:
            self.on_overdue(overdue)
        for item in fired:
            if item["late"]:
                continue
            if item["kind"] == "pomodoro":
                self._advance(item)
            else:
                self.on_due(item)

    # -- changes by the user -----------------------------------------------------------------

    def cancel(self, reminder_id: str | None = None) -> int:
        cancelled = 0
        for item in self.running():
            if reminder_id in (None, item["id"]) and self._store.move_reminder(
                item["id"], from_status="paused" if item["paused"] else "active", to_status="done"
            ):
                self._calm_down(item)
                cancelled += 1
        self._changed.set()
        return cancelled

    def pause(self, reminder_id: str) -> bool:
        return self._store.pause_reminder(reminder_id, self._clock())

    def resume(self, reminder_id: str) -> bool:
        resumed = self._store.resume_reminder(reminder_id, self._clock())
        self._changed.set()
        return resumed
