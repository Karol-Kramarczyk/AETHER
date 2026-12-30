"""duplicate-finder, study-pdf and git-scribe: what they find, what they save and what they refuse."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from aether.ai.local_model import LocalModel
from aether.database.sqlite_store import SQLiteStore
from aether.plugins.host import HostServices, duplicates, git_scribe, study_pdf
from aether.tools.models import RiskLevel, ToolExecutionError
from test_builtin_plugins import ROOT, Hub, host, hub, quick  # noqa: F401

SECRET = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
POLISH = "zażółć gęślą jaźń ZAŻÓŁĆ GĘŚLĄ JAŹŃ"


# -- duplicate-finder ----------------------------------------------------------------------------


@pytest.fixture
def photos(tmp_path: Path) -> Path:
    folder = tmp_path / "Zdjęcia"
    big = b"A" * 100_000 + b"srodek" + b"B" * 100_000
    files = {
        "a.jpg": big, "kopie/a (2).jpg": big, "kopie/a (3).jpg": big,
        "podobny.jpg": big.replace(b"srodek", b"SRODEK"),  # the same size, beginning and end
        "inny.jpg": b"C" * len(big), "maly.txt": b"x", "maly2.txt": b"x", "pusty1": b"", "pusty2": b"",
        "node_modules/p/a.jpg": big, ".venv/a.jpg": big, "hasła.txt": b"x",
    }  # fmt: skip
    for index, (name, data) in enumerate(files.items()):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        os.utime(path, (1_700_000_000 + index, 1_700_000_000 + index))
    return folder


def contents(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}


def test_duplicates_need_the_same_whole_content(quick: Hub, photos: Path) -> None:
    quick.enable("duplicate-finder")
    folder = quick.configure("duplicate-finder", folders=[str(photos)])["values"]["folders"][0]
    before = contents(photos)
    found = quick.run("duplicate-finder", "scan", folder=folder)
    assert contents(photos) == before and found["complete"]
    names = [[file["name"] for file in group["files"]] for group in found["groups"]]
    assert names == [["a.jpg", "a (2).jpg", "a (3).jpg"], ["maly.txt", "maly2.txt"]], "the oldest first, no lookalikes"
    size = (photos / "a.jpg").stat().st_size
    assert found["reclaimable"] == 2 * size + 1 and found["found"] == 2


def test_quarantine_needs_consent_keeps_an_original_and_can_be_undone(quick: Hub, photos: Path) -> None:
    quick.enable("duplicate-finder")
    folder = quick.configure("duplicate-finder", folders=[str(photos)])["values"]["folders"][0]
    before = contents(photos)
    found = quick.run("duplicate-finder", "scan", folder=folder)
    body = quick.run("duplicate-finder", "quarantine", 422, ref=found["scan"], picked="1,2,3")
    assert "co najmniej jeden plik" in body["detail"]
    task = quick.run("duplicate-finder", "quarantine", ref=found["scan"], picked="2,3")["task"]
    assert contents(photos) == before, "nothing moves before the consent"
    approval = quick.decide()
    assert approval["risk_level"] == "R2" and "Przeniesienie 2 kopii" in approval["expected_effect"]
    done = quick.wait(task["id"], "completed", "failed")
    assert done["status"] == "completed", done.get("error")
    after = contents(photos)
    assert "a.jpg" in after and not (photos / "kopie" / "a (2).jpg").exists()
    assert sorted(after.values()) == sorted(before.values()), "every file still exists"
    assert all((Path(done["result"]["path"]) / "kopie" / name).is_file() for name in ("a (2).jpg", "a (3).jpg"))

    again = quick.run("duplicate-finder", "scan", folder=folder)
    assert again["found"] == 1, "the quarantine itself is not searched"
    task = quick.run("duplicate-finder", "undo", ref=again["undo"]["ref"])["task"]
    quick.decide()
    quick.wait(task["id"], "completed")
    assert contents(photos) == before and quick.run("duplicate-finder", "scan")["undo"] is None


def test_refused_consent_and_changed_files_leave_everything(quick: Hub, photos: Path) -> None:
    quick.enable("duplicate-finder")
    folder = quick.configure("duplicate-finder", folders=[str(photos)])["values"]["folders"][0]
    found = quick.run("duplicate-finder", "scan", folder=folder)
    before = contents(photos)
    task = quick.run("duplicate-finder", "quarantine", ref=found["scan"], picked="2")["task"]
    quick.decide(False)
    quick.wait(task["id"], "cancelled", "failed")
    assert contents(photos) == before
    # The original was edited with its size and date kept: only a new hash can notice it.
    original = photos / "a.jpg"
    info = original.stat()
    original.write_bytes(b"Z" * info.st_size)
    os.utime(original, ns=(info.st_atime_ns, info.st_mtime_ns))
    result = quick.app.state.host_services.duplicates.quarantine(found["scan"], "2")
    assert result["moved"] == 0 and result["failed"] == ["a (2).jpg"] and (photos / "kopie" / "a (2).jpg").exists()


def test_undo_survives_a_restart_and_never_overwrites(tmp_path: Path, photos: Path) -> None:
    store = SQLiteStore(tmp_path / "d.db")
    store.initialize()
    finder = duplicates.DuplicateFinder(store, ())
    scan = finder.scan([str(photos)], str(photos))["scan"]
    finder.quarantine(scan, "2,3")
    (photos / "kopie" / "a (2).jpg").write_text("nowy plik", encoding="utf-8")
    later = duplicates.DuplicateFinder(store, ())
    result = later.undo(later.scan([], "")["undo"]["ref"])
    assert result["moved"] == 1 and (photos / "kopie" / "a (2).jpg").read_text(encoding="utf-8") == "nowy plik"
    assert later.scan([], "")["undo"]["count"] == 1, "the file that could not go back is still offered"


def test_duplicates_refuse_system_and_tool_folders(quick: Hub, photos: Path) -> None:
    quick.enable("duplicate-finder")
    refused = (Path.home().anchor, str(Path.home()), os.environ.get("SystemRoot", "C:/Windows"), str(photos / "node_modules"),
               str(photos / ".venv"), "\\\\serwer\\udzial")  # fmt: skip
    for folder in refused:
        quick.configure("duplicate-finder", 422, folders=[folder])
    quick.run("duplicate-finder", "scan", 422, folder=str(photos))


def test_duplicates_have_no_code_that_deletes() -> None:
    tree = ast.parse(Path(duplicates.__file__).read_text(encoding="utf-8"))
    called = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
    assert not called & {"unlink", "remove", "rmdir", "rmtree", "write_text", "write_bytes"}


# -- study-pdf -----------------------------------------------------------------------------------

CARD = f"""# Fotosynteza

Zdanie z **pogrubieniem** i `kodem`: {POLISH}.

## Najważniejsze

- pierwszy ąęł
  - zagnieżdżony ńóś
1. krok źż

**Chlorofil** – zielony barwnik
ATP :: nośnik energii

```python
print("łódź")
```

> Uwaga na światło
"""


def pdf_text(path: Path) -> tuple[int, str, tuple[float, float]]:
    pypdfium2 = pytest.importorskip("pypdfium2")
    document = pypdfium2.PdfDocument(path.read_bytes())
    try:
        page = document[0]
        return len(document), page.get_textpage().get_text_range(), page.get_size()
    finally:
        document.close()


def test_pdf_has_one_a4_page_with_polish_letters(quick: Hub, tmp_path: Path) -> None:
    pytest.importorskip("fpdf")
    quick.enable("study-pdf")
    target = tmp_path / "Karty"
    target.mkdir()
    quick.configure("study-pdf", folder=str(target))
    preview = quick.run("study-pdf", "preview", text=CARD)
    assert preview["format"] == "pdf" and preview["image"].startswith("data:image/png;base64,")
    assert not list(target.iterdir()), "the preview saves nothing"
    saved = quick.run("study-pdf", "save", text=CARD, name="Biologia:  żółw.pdf")
    path = Path(saved["path"])
    assert path == target / "Biologia żółw.pdf"
    pages, text, size = pdf_text(path)
    assert pages == 1 and [round(value) for value in size] == [595, 842]
    flat = " ".join(text.split())
    for word in (*POLISH.split(), "Fotosynteza", "Chlorofil", "łódź", "ATP", "zagnieżdżony"):
        assert word in flat
    assert "**" not in flat and "`" not in flat
    second = quick.run("study-pdf", "save", text=CARD, name="Biologia: żółw.pdf")
    assert Path(second["path"]).name == "Biologia żółw (2).pdf", "an existing file is never replaced"


def test_card_that_is_too_long_is_refused_instead_of_cut() -> None:
    pytest.importorskip("fpdf")
    blocks = study_pdf.parse("\n\n".join(f"Akapit numer {n} " + "treść " * 20 for n in range(40)))
    assert len(study_pdf.make_pdf("Długa", blocks)) > 1000
    with pytest.raises(ToolExecutionError, match="nie mieści się"):
        study_pdf.make_pdf("Za długa", blocks * 8)


def test_without_the_library_a_printable_page_is_saved(host: HostServices, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(study_pdf, "pdf_available", lambda: False)
    assert host.study.sources("")["format"] == "html"
    saved = host.study.save("", "", "# <b>Tytuł</b>\n\n" + POLISH, "karta")
    page = Path(saved["path"]).read_text(encoding="utf-8")
    assert saved["path"].endswith("karta.html") and "@page{size:A4" in page and POLISH in page and "<b>Tytuł" not in page


def test_card_sources_and_opening(quick: Hub, tmp_path: Path) -> None:
    quick.enable("study-pdf")
    study = quick.app.state.host_services.study
    opened: list[str] = []
    study._opener = opened.append
    notes = study._notes_dir
    notes.mkdir(exist_ok=True)
    (notes / "Historia.md").write_text("# Chrzest Polski\n\n966", encoding="utf-8")
    (notes / "sekret.md").write_text(f"klucz {SECRET}", encoding="utf-8")
    document = quick.app.state.host_services.markdown.save("Wzory", "E = mc2")
    ids = {row["id"] for row in quick.run("study-pdf", "sources")["sources"]}
    assert {f"doc:{document['id']}", "note:Historia.md"} <= ids
    assert quick.run("study-pdf", "load", source="note:Historia.md")["text"].endswith("966")
    for source in ("note:sekret.md", "note:../aether.db", "note:C:/Windows/win.ini", "doc:999", "file:x"):
        quick.run("study-pdf", "load", 422, source=source)
    saved = quick.run("study-pdf", "save", text="# A\n\nb", name="../../poza")
    path = Path(saved["path"])
    assert path.parent == tmp_path / "ws" / "karty" and path.stem == "poza"
    quick.run("study-pdf", "open", ref=saved["ref"])
    quick.run("study-pdf", "open", ref=saved["ref"], folder=True)
    quick.run("study-pdf", "open", 422, ref="0" * 32)
    assert opened == [str(path), str(path.parent)]


# -- git-scribe ----------------------------------------------------------------------------------


def git(repo: Path, *args: str) -> str:
    env = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    names = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false")
    done = subprocess.run(["git", "-C", str(repo), *names, *args], capture_output=True, text=True, encoding="utf-8", env=env, check=True)
    return done.stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    folder = tmp_path / "projekt"
    (folder / "src").mkdir(parents=True)
    git(folder, "init", "-b", "main")
    (folder / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    git(folder, "add", ".")
    git(folder, "commit", "-m", "feat: początek")
    (folder / "src" / "a.py").write_text(f"x = 2\nłódka = 'żółta'\nkey = '{SECRET}'\n", encoding="utf-8")
    (folder / ".env").write_text("HASLO=tajne-z-env\n", encoding="utf-8")
    git(folder, "add", "-f", ".")
    (folder / "luzem.txt").write_text("x", encoding="utf-8")
    return folder


def state(repo: Path) -> tuple[str, str]:
    return git(repo, "rev-parse", "HEAD"), git(repo, "status", "--short")


def ollama(quick: Hub, answer: str | None) -> list[dict[str, Any]]:
    """Replaces Ollama; the returned list collects what it was asked."""
    asked: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1"
        if answer is None:
            raise httpx.ConnectError("off")
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen", "size": 1}]})
        asked.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": answer}})

    quick.app.state.local_model._transport = httpx.MockTransport(respond)
    return asked


def finished(quick: Hub, path: str) -> dict[str, Any]:
    first = quick.run("git-scribe", "describe", repository=path)
    assert first["source"] is None and len(first["proposals"]) >= 2, "simple proposals come at once"
    for _ in range(100):
        result = quick.run("git-scribe", "result", ref=first["job"])
        if result["ready"]:
            return result
        time.sleep(0.05)
    raise AssertionError("no answer")


def test_scribe_describes_locally_without_secrets_and_changes_nothing(quick: Hub, repo: Path) -> None:
    quick.enable("git-scribe")
    path = quick.configure("git-scribe", repositories=[str(repo)])["values"]["repositories"][0]
    before = state(repo)
    asked = ollama(quick, json.dumps({
        "summary": "Zmieniono wartość x.",
        "messages": ["fix(src): poprawa wartości x", 'feat: dodanie "łódki" $(calc) `rm`', "nie pasuje do wzorca", "feat: początek"],
    }))  # fmt: skip
    shown = quick.run("git-scribe", "status", repository=path)
    assert {item["name"]: item["private"] for item in shown["staged"]} == {"src/a.py": False, ".env": True}
    assert shown["branch"] == "main" and any("luzem.txt" in line for line in shown["status"])
    result = finished(quick, path)
    assert result["source"] == "qwen" and result["left_out"] == 1
    assert [item["command"] for item in result["proposals"]] == [
        'git commit -m "fix(src): poprawa wartości x"', 'git commit -m "feat: dodanie łódki (calc) rm"',
    ]  # fmt: skip
    prompt = json.dumps(asked, ensure_ascii=False)
    assert "żółta" in prompt and SECRET not in prompt and "tajne-z-env" not in prompt and ".env" not in prompt
    assert asked[0]["format"] == "json" and state(repo) == before and not quick.web.requests


def test_scribe_works_without_a_model(quick: Hub, repo: Path) -> None:
    quick.enable("git-scribe")
    path = quick.configure("git-scribe", repositories=[str(repo)])["values"]["repositories"][0]
    for answer in (None, "to nie jest JSON"):
        ollama(quick, answer)
        result = finished(quick, path)
        assert result["source"] is None and 2 <= len(result["proposals"]) <= 3 and "a.py" in result["description"]


def test_scribe_asks_before_using_the_cloud(quick: Hub, repo: Path) -> None:
    quick.enable("git-scribe")
    path = quick.configure("git-scribe", repositories=[str(repo)])["values"]["repositories"][0]
    sent: list[str] = []
    scribe = quick.app.state.host_services.scribe
    scribe._cloud = lambda _system, text: (sent.append(text) or '{"summary": "S", "messages": ["fix: a b c"]}', "gemini")
    task = quick.run("git-scribe", "describe_cloud", repository=path)["task"]
    assert not sent
    approval = quick.decide()
    assert approval["risk_level"] == "R2" and "Google Gemini" in approval["expected_effect"]
    done = quick.wait(task["id"], "completed", "failed")
    assert done["status"] == "completed" and done["result"]["source"] == "gemini"
    assert len(sent) == 1 and SECRET not in sent[0] and "tajne-z-env" not in sent[0]


def test_scribe_can_only_read(host: HostServices, repo: Path) -> None:
    for name in ("push", "commit", "reset", "checkout", "clean", "fetch", "add"):
        with pytest.raises(ToolExecutionError, match="zablokowane"):
            git_scribe.git_command("git", str(repo), name)
    assert {command[0] for command in git_scribe.COMMANDS.values()} == {"status", "diff", "log"}
    with pytest.raises(ToolExecutionError, match="ustawieniach"):
        host.scribe.describe([], str(repo))
    with pytest.raises(ToolExecutionError, match="R2"):
        host.call("git-scribe", "scribe.cloud", {"repository": str(repo)}, RiskLevel.R0)


def test_scribe_does_not_start_programs_from_the_repository(host: HostServices, repo: Path) -> None:
    marker = repo.parent / "uruchomiono"
    git(repo, "config", "diff.external", f"touch '{marker.as_posix()}'")
    git(repo, "config", "diff.zly.textconv", f"touch '{marker.as_posix()}'")
    (repo / ".gitattributes").write_text("*.py diff=zly\n", encoding="utf-8")
    host.scribe.describe([str(repo)], str(repo))
    host.scribe.status([str(repo)], str(repo))
    assert not marker.exists()


def test_scribe_refuses_private_keys_and_empty_staging(host: HostServices, repo: Path) -> None:
    (repo / "notatka.txt").write_text("-----BEGIN RSA PRIVATE KEY-----\nabc\n", encoding="utf-8")
    git(repo, "add", "notatka.txt")
    with pytest.raises(ToolExecutionError, match="klucz prywatny"):
        host.scribe.describe([str(repo)], str(repo))
    git(repo, "commit", "-m", "x")
    with pytest.raises(ToolExecutionError, match="git add"):
        host.scribe.describe([str(repo)], str(repo))


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("feat(api)!: nowe API.", "feat(api): nowe API"), ("Feat: zły typ", None), ("fix: a\nrm -rf b", "fix: a rm -rf b"),
        ("docs: 100% $HOME `x` \"y\" !z", "docs: 100 HOME x y z"), (5, None), ("fix:", None),
    ],
)  # fmt: skip
def test_messages_are_safe_to_paste(raw: Any, clean: str | None) -> None:
    assert git_scribe.clean_message(raw) == clean


def test_local_answer_keeps_its_old_defaults() -> None:
    seen: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "tak"}})

    LocalModel(httpx.MockTransport(respond)).answer("?", "m")
    assert "format" not in seen[0] and "po polsku" in seen[0]["messages"][0]["content"]


def test_new_plugins_are_off_by_default() -> None:
    for plugin_id, category in (("duplicate-finder", "productivity"), ("study-pdf", "productivity"), ("git-scribe", "dev")):
        manifest = json.loads((ROOT / "plugins" / plugin_id / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["category"] == category and manifest["risk_level"] == "R0"
