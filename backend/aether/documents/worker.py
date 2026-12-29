"""Isolated PDF/DOCX converter: bytes on stdin, one JSON line on stdout. Run with ``python -I``."""

from __future__ import annotations

import io
import json
import sys


def main() -> int:
    extension = sys.argv[1] if len(sys.argv) > 1 else ""
    if extension not in {".pdf", ".docx"}:
        result = {"error": "unsupported"}
    else:
        try:
            from markitdown import MarkItDown, StreamInfo

            converted = MarkItDown(enable_plugins=False).convert_stream(
                io.BytesIO(sys.stdin.buffer.read()), stream_info=StreamInfo(extension=extension)
            )
            result = {"text": converted.text_content or ""}
        except ImportError:
            result = {"error": "missing"}
        except Exception as exc:
            result = {"error": type(exc).__name__}
    sys.stdout.buffer.write(json.dumps(result).encode("utf-8") + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
