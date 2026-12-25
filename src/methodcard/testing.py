"""The generated tests of a package's cards.

One line in a test module of the package::

    from methodcard.testing import method_suite

    TestMethodCards = method_suite("freeofcharge")

gives a test class with ``test_modules_import`` (every module imports; those that need a
missing optional extra are skipped with a message) and, for every registered method of the
package:

- ``test_card``: the card is complete (a docstring summary, components registered);
- ``test_docs_match``: the cards griffe reads for the docs equal the runtime ones;
- ``test_symbolic``: each SymPy rule matches the implementation (needs ``sympy``); a
  rule function that raises fails here, as ``<card>-rules``;
- ``test_convergence``: the observed order matches ``order`` (marker ``convergence``).
"""

from __future__ import annotations

import importlib.util
import re
from collections.abc import Collection
from importlib import metadata
from pathlib import Path

import pytest

from methodcard.checks import check_order, check_rule
from methodcard.registry import Entry, entries, load


def _search_path(package: str) -> Path:
    """The directory that holds the package (``src`` in a src layout)."""
    spec = importlib.util.find_spec(package)
    if spec is None or not spec.submodule_search_locations:
        raise ModuleNotFoundError(f"{package} is not an installed package")
    return Path(next(iter(spec.submodule_search_locations))).parent


def _extras(package: str) -> tuple[dict[str, list[str]], set[str]]:
    """The optional dependencies of a package with their extras, and the required ones."""
    optional: dict[str, list[str]] = {}
    required: set[str] = set()
    for name in set(metadata.packages_distributions().get(package, ())):
        for requirement in metadata.requires(name) or ():
            match = re.match(r"[\w.-]+", requirement)
            assert match is not None
            module = re.sub(r"[-_.]+", "_", match[0]).lower()
            extra = re.search(r"""extra\s*==\s*["']([^"']+)""", requirement)
            if extra:
                optional.setdefault(module, []).append(extra[1])
            else:
                required.add(module)
    return optional, required


def _missing_extra(
    package: str, error: BaseException, optional: Collection[str]
) -> str | None:
    """What a module that failed to import lacks, if that is an optional dependency."""
    cause: BaseException | None = error
    while cause is not None and not isinstance(cause, ModuleNotFoundError):
        # a package may raise its own ImportError, with a hint, from the original one
        cause = cause.__cause__ if isinstance(cause, ImportError) else None
    if cause is None or not cause.name:
        return None
    module = cause.name.split(".", 1)[0]
    if module == package or importlib.util.find_spec(module) is not None:
        return None
    if module in optional:
        return f"{module} (optional)"
    extras, required = _extras(package)
    key = module.lower()
    if key not in extras or key in required:
        return None
    return f"{module} (extra {' or '.join(sorted(set(extras[key])))})"


def _rule_keys(entry: Entry) -> list[str | None]:
    """The keys of an entry's rules; ``None`` alone if they cannot be built.

    A rule function that raises must not break the collection, nor hide its rules.
    """
    try:
        return list(entry.rules())
    except Exception:
        return [None]


def method_suite(package: str, *, optional: Collection[str] = ()) -> type:
    """A pytest test class checking every card of a package.

    Args:
        package: The top-level package; all its modules (outside ``tests``) are imported.
        optional: Modules that may be missing, besides the dependencies of the package's
            extras: those imported under another name than their distribution's
            (``"cupy"`` of ``cupy-cuda12x``).

    Returns:
        The class; assign it to a name starting with ``Test``.
    """
    if isinstance(optional, str):
        raise TypeError("optional must be a collection of module names, not a string")
    failed = load(package)
    skipped: dict[str, str] = {}
    for module, error in list(failed.items()):
        missing = _missing_extra(package, error, optional)
        if missing is not None:
            skipped[module] = missing
            del failed[module]

    def not_loaded(name: str) -> bool:
        """Whether a card belongs to a module skipped for a missing extra."""
        return any(name.startswith(f"{module}.") for module in skipped)

    found = entries(package)
    ids = list(found)
    rules = [
        pytest.param(name, key, id=f"{name}-{'rules' if key is None else key}")
        for name, entry in found.items()
        for key in _rule_keys(entry)
    ]
    problems = [name for name, entry in found.items() if entry.problem is not None]
    static: dict[str, dict] = {}

    def docs_cards() -> dict[str, dict]:
        if not static:
            from methodcard.export import export

            for card in export(package, [_search_path(package)])["cards"]:
                static[card["name"]] = card
        return static

    class MethodSuite:
        def test_modules_import(self) -> None:
            assert not failed, f"modules that failed to import: {failed}"
            if skipped:
                reasons = [f"{module} needs {why}" for module, why in skipped.items()]
                pytest.skip(f"modules not checked: {'; '.join(reasons)}")

        def test_has_cards(self) -> None:
            assert found, f"{package} registers no method cards"

        @pytest.mark.parametrize("name", ids)
        def test_card(self, name: str) -> None:
            card = found[name].card
            assert card.summary, f"{name} needs a docstring"
            missing = [
                part
                for part in card.components
                if part not in entries() and not not_loaded(part)
            ]
            assert not missing, f"{name}: components without a card: {missing}"

        @pytest.mark.parametrize("name", ids)
        def test_docs_match(self, name: str) -> None:
            cards = docs_cards()
            assert name in cards, (
                f"{name}: the docs do not see this card; write its metadata as"
                " literals in the class body or the @method(...) call"
            )
            fields = {key: cards[name][key] for key in found[name].card.to_dict()}
            assert fields == found[name].card.to_dict()

        def test_no_docs_only_cards(self) -> None:
            extra = sorted(
                name for name in set(docs_cards()) - set(found) if not not_loaded(name)
            )
            assert not extra, (
                f"cards in the docs but not registered at runtime: {extra}"
            )

        @pytest.mark.parametrize(("name", "key"), rules)
        def test_symbolic(self, name: str, key: str | None) -> None:
            pytest.importorskip("sympy")
            entry: Entry = found[name]
            if key is None:  # the rules could not be built at collection
                try:
                    entry.rules()
                except ImportError as error:
                    missing = _missing_extra(package, error, optional)
                    if missing is None:
                        raise
                    pytest.skip(f"the rules need {missing}")
                pytest.fail(f"{name}: the rules failed at collection, not on a retry")
            assert key in entry.card.equations, f"{name}: rule {key!r} has no equation"
            check_rule(entry.rules()[key], entry.obj)

        @pytest.mark.convergence
        @pytest.mark.parametrize("name", problems)
        def test_convergence(self, name: str) -> None:
            entry = found[name]
            assert entry.card.order is not None, f"{name}: a problem but no order"
            assert entry.problem is not None
            check_order(entry.problem(), entry.card.order)

    MethodSuite.__name__ = MethodSuite.__qualname__ = f"MethodSuite[{package}]"
    return MethodSuite
