"""Links between the user's own notes, scratchpad and conversations, found locally by shared words."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any

from aether.config.secret_scan import looks_like_secret
from aether.core.tasks.computer_commands import fold
from aether.database.sqlite_store import SQLiteStore

MAX_NOTES = 80
MAX_CONVERSATIONS = 80
MAX_LINKS_PER_NODE = 5
EXCERPT = 280
_WORD = re.compile(r"[^\W\d_]{4,}")
_STEM = 6  # enough to join Polish inflections: "projekt", "projektu", "projektem"
_STOPWORDS = frozenset(
    fold(word)
    for word in (
        "albo ale bardzo bez był była było były będzie będą chce chcę ciebie coś czego czemu czyli czym dalej dla "
        "dlaczego dobra dobrze dobry dzięki dzisiaj gdzie jaka jaki jakie jakiś jako jest jestem jeszcze jeśli jeżeli "
        "każdy kiedy kilka która które którego której który których mają może możesz można mnie moja moje mogę musi "
        "napisz nawet nich niego niej niech oraz podaj pokaż pomóż potem powinien proszę przed przez przy raczej razem "
        "robi siebie sobie swoje takie taki tego teraz tego tylko twoje tutaj tych tym tyle wiem więc wszystko wtedy "
        "wyjaśnij zawsze zrób zrobić żeby about after also because been before being both could does doing done each "
        "from give have here into just know like made make more most much must need only other over please really said "
        "same should show some such tell than that their them then there these they thing this those through time used "
        "using very want well were what when where which while will with without would write your aether"
    ).split()
)


def _terms(text: str) -> dict[str, str]:
    """Stem → the first written form, without the words that link everything with everything."""
    found: dict[str, str] = {}
    for word in _WORD.findall(text):
        folded = fold(word)
        if folded not in _STOPWORDS:
            found.setdefault(folded[:_STEM], word.lower())
    return found


def _documents(store: SQLiteStore, notes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []

    def add(node_id: str, kind: str, title: str, text: str, updated: str) -> None:
        text = " ".join(text.split())
        # Something that looks like a password or a key never leaves its place, not even for a local view.
        if text and not looks_like_secret(f"{title} {text}"):
            documents.append(
                {"id": node_id, "kind": kind, "title": " ".join(title.split())[:80] or text[:60],
                 "text": text, "updated": updated}
            )  # fmt: skip

    for note in notes[:MAX_NOTES]:
        lines = note["content"].strip().splitlines() or [""]
        add(f"note:{note['id']}", "note", lines[0].lstrip("# "), f"{note['content']} {' '.join(note['tags'])}", note["updated"])
    scratchpad = store.get_setting("assistant.scratchpad", "") or ""
    for index, part in enumerate(re.split(r"\n\s*\n", scratchpad)[:20]):
        if part.strip():
            add(f"pad:{index}", "scratchpad", part.strip().splitlines()[0].lstrip("# "), part, "")
    for item in store.list_conversations(limit=MAX_CONVERSATIONS):
        messages = store.list_messages(item["id"], limit=30)
        # The user's own words say best what a conversation was about.
        asked = " ".join(m["content"][:600] for m in messages if m["role"] == "user")
        add(f"chat:{item['id']}", "conversation", item["title"] or "", asked, item["updated_at"])
    return documents


def _clusters(count: int, links: list[tuple[float, int, int]]) -> list[int]:
    """Label propagation in a fixed order, so the same notes always give the same groups."""
    neighbours: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for weight, a, b in links:
        neighbours[a].append((b, weight))
        neighbours[b].append((a, weight))
    labels = list(range(count))
    for _round in range(12):
        changed = False
        for node in sorted(neighbours, key=lambda n: (-len(neighbours[n]), n)):
            votes: dict[int, float] = defaultdict(float)
            for other, weight in neighbours[node]:
                votes[labels[other]] += weight
            best = max(votes, key=lambda label: (votes[label], label == labels[node], -label))
            if best != labels[node]:
                labels[node], changed = best, True
        if not changed:
            break
    return labels


def build_graph(store: SQLiteStore, notes: list[dict[str, Any]]) -> dict[str, Any]:
    documents = _documents(store, notes)
    terms = [_terms(f"{doc['title']} {doc['text']}") for doc in documents]
    spread = Counter(stem for found in terms for stem in found)
    # A word used in most places says nothing about a link between two of them.
    ceiling = max(3, round(len(documents) * 0.35))
    useful = {s: math.log(1 + len(documents) / n) for s, n in spread.items() if 2 <= n <= ceiling}

    holders: dict[str, list[int]] = defaultdict(list)
    for index, found in enumerate(terms):
        for stem in found:
            if stem in useful:
                holders[stem].append(index)
    weights: dict[tuple[int, int], float] = defaultdict(float)
    shared: dict[tuple[int, int], list[str]] = defaultdict(list)
    for stem, places in holders.items():
        for at, a in enumerate(places):
            for b in places[at + 1 :]:
                weights[a, b] += useful[stem]
                shared[a, b].append(stem)
    used: Counter[int] = Counter()
    links: list[tuple[float, int, int]] = []
    for (a, b), weight in sorted(weights.items(), key=lambda item: (-item[1], item[0])):
        if used[a] < MAX_LINKS_PER_NODE and used[b] < MAX_LINKS_PER_NODE:
            used[a] += 1
            used[b] += 1
            links.append((weight, a, b))
    labels = _clusters(len(documents), links)

    def words(index: int, limit: int) -> list[str]:
        ranked = sorted((s for s in terms[index] if s in useful), key=lambda s: (-useful[s], s))
        return [terms[index][stem] for stem in ranked[:limit]]

    return {
        "nodes": [
            {"id": doc["id"], "kind": doc["kind"], "title": doc["title"], "excerpt": doc["text"][:EXCERPT],
             "updated": doc["updated"], "cluster": labels[index], "terms": words(index, 6)}
            for index, doc in enumerate(documents)
        ],
        "links": [
            {"source": documents[a]["id"], "target": documents[b]["id"], "weight": round(weight, 2),
             "terms": [terms[a][stem] for stem in sorted(shared[a, b], key=lambda s: -useful[s])[:4]]}
            for weight, a, b in links
        ],
    }  # fmt: skip
