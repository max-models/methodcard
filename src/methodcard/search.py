"""Find methods by words in the cards of every package below a folder, without importing them."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import scope_profiler as sp

from methodcard._profiling import PROFILE_TAGS
from methodcard.export import export

#: How much a word counts where it is found. The name and the summary say what a method is.
WEIGHTS = {
    "name": 4.0,
    "summary": 3.0,
    "module": 1.5,
    "equations": 1.5,
    "supports": 1.5,
    "assumptions": 1.0,
    "components": 0.5,
    "references": 0.5,
}
#: The processes that read packages at once.
WORKERS = 4


def packages(root: str | Path) -> list[tuple[str, Path]]:
    """The packages that use methodcard in the checkouts directly below ``root``.

    A checkout is a folder with ``src/<package>/__init__.py``; ``root`` itself may be one.
    Of two checkouts of one package, the one in a folder of its name is read.

    Args:
        root: The folder of checkouts.

    Returns:
        ``(package, its src folder)``, by name.
    """
    root = Path(root)
    found: dict[str, Path] = {}
    for checkout in [root, *sorted(path for path in root.iterdir() if path.is_dir())]:
        if checkout.name.startswith(".") and checkout != root:
            continue
        for init in sorted(checkout.glob("src/*/__init__.py")):
            package = init.parent
            own = checkout.name.replace("-", "_").lower() == package.name
            if package.name in found and not own:
                continue
            if any(
                "methodcard" in path.read_text(encoding="utf-8", errors="ignore")
                for path in package.rglob("*.py")
            ):
                found[package.name] = package.parent
    return sorted(found.items())


def _read(item: tuple[str, Path]) -> tuple[str, list[dict[str, Any]], str | None]:
    """The cards of one package, or why they cannot be read."""
    package, source = item
    try:
        return package, export(package, [source])["cards"], None
    except Exception as error:  # noqa: BLE001 -- one broken checkout must not hide the others
        return package, [], f"{type(error).__name__}: {error}"


@sp.profile("methodcard.collect", tags=PROFILE_TAGS)
def collect(root: str | Path) -> list[dict[str, Any]]:
    """The cards of all packages below ``root``, as `export` writes them.

    A package that cannot be read is left out, with a note on standard error.
    """
    found = packages(root)
    if len(found) > 1:
        with ProcessPoolExecutor(min(WORKERS, len(found))) as pool:
            results = list(pool.map(_read, found))
    else:
        results = [_read(item) for item in found]
    cards = []
    for package, read, problem in results:
        if problem is not None:
            print(f"methodcard: {package} left out: {problem}", file=sys.stderr)
        cards += read
    return cards


def words(text: str) -> list[str]:
    """The words of a text in lower case; ``BorisPush`` and ``push_markers`` are split."""
    split = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    split = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", split)
    return re.findall(r"[a-z0-9]+", split.lower())


def _texts(card: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """The searched parts of a card, by the key of their weight."""
    yield "name", card["name"].removeprefix(card["module"])
    yield "module", card["module"]
    yield "summary", card["summary"]
    yield "equations", " ".join(card["equations"])
    yield "supports", " ".join(f"{k} {v}" for k, v in card["supports"].items() if v)
    if card["conserves"]:
        yield "supports", " ".join(["conserves", *card["conserves"]])
    yield "assumptions", " ".join(card["proofs"].values())
    for key in ("assumptions", "components", "references"):
        yield key, " ".join(card[key])


def _matches(wanted: str, present: Iterable[str]) -> bool:
    """Whether a word is there: the start of one is enough (``collision`` finds ``collisions``)."""
    return any(word.startswith(wanted) for word in present)


def search(cards: Sequence[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """The cards that match a query, best first.

    Cards with more of the query's words come first, then those that have them in their
    name or summary.

    Args:
        cards: The cards, from `collect` or `export`.
        query: Words, in any order.

    Returns:
        The cards with at least half of the words.
    """
    wanted = list(dict.fromkeys(words(query)))
    ranked = []
    for card in cards:
        best = dict.fromkeys(wanted, 0.0)
        for key, text in _texts(card):
            present = set(words(text))
            for word in wanted:
                if WEIGHTS[key] > best[word] and _matches(word, present):
                    best[word] = WEIGHTS[key]
        hits = sum(weight > 0.0 for weight in best.values())
        if hits and 2 * hits >= len(wanted):
            ranked.append((-hits, -sum(best.values()), card["name"], card))
    return [entry[-1] for entry in sorted(ranked, key=lambda entry: entry[:3])]


def named(cards: Sequence[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    """The cards with a qualified name, or whose name ends in ``name`` (``BorisPusher.push``)."""
    exact = [card for card in cards if card["name"] == name]
    return exact or [card for card in cards if card["name"].endswith(f".{name}")]
