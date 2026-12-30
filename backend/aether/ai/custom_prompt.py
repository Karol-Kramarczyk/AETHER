"""The user's own additions to the chat prompt: a field in Settings and an optional text file.

They only shape the style of answers. What AETHER may do is decided by Permission Manager in code, not by any prompt.
"""

from __future__ import annotations

from pathlib import Path

from aether.database.sqlite_store import SQLiteStore

SETTING_CUSTOM_INSTRUCTIONS = "ai.custom_instructions"
MAX_INSTRUCTIONS = 1500
MAX_FILE_BYTES = 4096
FILE_NAME = "custom_prompt.txt"


class CustomPrompt:
    def __init__(self, store: SQLiteStore, folder: Path) -> None:
        self._store = store
        self.path = folder / FILE_NAME

    def instructions(self) -> str:
        return (self._store.get_setting(SETTING_CUSTOM_INSTRUCTIONS, "") or "")[:MAX_INSTRUCTIONS]

    def save(self, text: str) -> None:
        text = text.strip()
        if len(text) > MAX_INSTRUCTIONS:
            raise ValueError("Dodatkowe instrukcje mogą mieć do 1500 znaków.")
        self._store.set_setting(SETTING_CUSTOM_INSTRUCTIONS, text)

    def file(self) -> tuple[str, str | None]:
        """Text of the file and a problem to show; a file that is too long is not used in part."""
        try:
            if not self.path.is_file():
                return "", None
            if self.path.stat().st_size > MAX_FILE_BYTES:
                return "", "Plik promptu ma ponad 4 KB, więc nie jest używany."
            return self.path.read_bytes().decode("utf-8-sig").strip(), None
        except UnicodeDecodeError:
            return "", "Plik promptu nie jest zapisany w UTF-8, więc nie jest używany."
        except OSError:
            return "", "Nie udało się odczytać pliku promptu."

    def ensure_file(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(exist_ok=True)
        return self.path

    def text(self) -> str:
        """Both sources together; read for every question, so a change works at once."""
        return "\n\n".join(part for part in (self.instructions(), self.file()[0]) if part)
