"""Which bar should slide out by the Orb for a command. No bar is the usual answer: only measurable things have one."""

from __future__ import annotations

from typing import Any

_LONG_TOOLS = ("browser.", "knowledge.", "vision.", "dev.run_checks", "files.locate", "files.search", "sandbox.")


def _percent(value: Any) -> int | None:
    return max(0, min(100, round(value))) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _audio(output: dict[str, Any], program: str | None) -> dict[str, Any] | None:
    level = _percent(output.get("volume"))
    if level is None:
        return None
    return {"kind": "audio", "program": program, "volume": level, "muted": bool(output.get("muted"))}


def widget_for(tool: str | None, args: dict[str, Any] | None, output: Any) -> dict[str, Any] | None:
    """A typed description of the bar for the result of one tool, or None."""
    args = args or {}
    if not isinstance(output, dict) or output.get("dry_run"):
        return None
    action = args.get("action")
    if tool == "windows.audio" and output.get("supported", True):
        return _audio(output, output.get("app_name"))
    if tool == "windows.audio_mixer" and output.get("program"):
        return _audio(output, str(output["program"]))
    if tool == "windows.audio_routing" and str(action).startswith("mic_"):
        return {"kind": "audio", "program": None, "volume": None, "muted": None}
    if tool == "computer.media":
        if str(action).startswith("volume"):
            return {"kind": "audio", "program": None, "volume": None, "muted": None}
        return {"kind": "media"}
    if tool == "windows.media_capture" and action in {"media_now_playing", "media_control"}:
        return {"kind": "media"} if action == "media_control" or output.get("status") else None
    if tool == "reminders.manage" and output.get("timer_id"):
        return {"kind": "timer", "timer_id": output["timer_id"]}
    if tool == "system.briefing":
        return {"kind": "telemetry", **(output.get("telemetry") or {})}
    if tool == "system.brief" and args.get("part") == "system":
        return {"kind": "telemetry"}
    if tool == "windows.hardware_net" and action in {"top_processes", "gpu_status"}:
        return {"kind": "telemetry"}
    return None


def for_task(task: dict[str, Any] | None) -> dict[str, Any] | None:
    """The bar for a task: progress while it works, then the result of the last step that has a bar."""
    if not task:
        return None
    steps = task.get("steps") or []
    if task["status"] == "running":
        step = next((item for item in steps if item["status"] == "running"), None)
        if step is None or (len(steps) < 2 and not str(step.get("tool_name") or "").startswith(_LONG_TOOLS)):
            return None
        done = sum(item["status"] == "completed" for item in steps)
        return {"kind": "task_progress", "label": step["title"], "step": done + 1, "total": len(steps)}
    if task["status"] != "completed":
        return None
    for step in reversed(steps):
        if found := widget_for(step.get("tool_name"), step.get("tool_args"), step.get("result")):
            return found
    return None
