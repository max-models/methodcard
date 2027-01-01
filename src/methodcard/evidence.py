"""What backs the claims of a card, and whether its code changed since it was checked.

``pytest --methodcard-update`` writes ``methodcards.json`` into the package. For each card it
holds a fingerprint of the code, one of the card, and the claims whose test passed:

- ``equations.<key>``: ``"rule"``, the implementation matches the SymPy rule;
- ``order``: ``"measured"``;
- ``conserves.<key>`` and ``limits.<key>``: ``"tested"``;
- ``proofs.<ID>``: ``"lean"``, ``"lean in part"``, ``"reviewed"`` or ``"not reviewed"``, the proof is in the catalogue and its
  numerical check passes.

A claim that is not listed is text only. When the code or the card differs from the
fingerprints, nothing is claimed until the tests have run again. The fingerprint is that of the
method's own source: a kernel it calls in another file does not count.
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any, TypeGuard

from methodcard.card import FIELDS, MethodCard

#: The file in the package folder.
FILE = "methodcards.json"
#: Runtime-only declarations, no part of the code either.
RUNTIME_FIELDS = ("symbolic", "checks")

_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


class MethodCardWarning(UserWarning):
    """The code of a method changed and its card did not."""


def is_method_decorator(node: ast.expr) -> TypeGuard[ast.Call]:
    """Whether a decorator is a call of ``method`` (or ``methodcard.method``)."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    return name == "method"


def _dump(value: Any) -> str:
    """A node as text that is the same on every Python version (``ast.dump`` is not)."""
    if isinstance(value, ast.AST):
        parts = [
            f"{name}={_dump(item)}"
            for name, item in ast.iter_fields(value)
            if item is not None and item != [] and name not in ("ctx", "kind")
        ]
        return f"{type(value).__name__}({','.join(parts)})"
    if isinstance(value, list):
        return f"[{','.join(map(_dump, value))}]"
    return repr(value)


def _is_docstring(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _is_card_field(node: ast.stmt) -> bool:
    """Whether a statement of a class body declares a part of its card."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target = node.targets[0]
    elif isinstance(node, ast.AnnAssign):
        target = node.target
    else:
        return False
    return isinstance(target, ast.Name) and target.id in (*FIELDS, *RUNTIME_FIELDS)


def _own_code(node: ast.AST) -> str:
    """A definition without its docstring, its card and the members with their own card."""
    assert isinstance(node, _DEFINITIONS)
    body = node.body[1:] if node.body and _is_docstring(node.body[0]) else node.body
    if isinstance(node, ast.ClassDef):
        body = [
            item
            for item in body
            if not _is_card_field(item)
            and not (
                isinstance(item, _DEFINITIONS)
                and any(map(is_method_decorator, item.decorator_list))
            )
        ]
    header = [
        _dump(value)
        for name, value in ast.iter_fields(node)
        if name not in ("body", "decorator_list") and value not in (None, [])
    ]
    decorators = [d for d in node.decorator_list if not is_method_decorator(d)]
    return "|".join([*header, _dump(decorators), _dump(body)])


@lru_cache(maxsize=256)
def _tree(path: Path, changed: int) -> ast.Module:
    """The parsed file; ``changed`` is its time stamp, so that an edit is read again."""
    return ast.parse(path.read_text(encoding="utf-8"))


def _named(body: Iterable[ast.stmt], name: str) -> list[ast.AST]:
    """The definitions of a name in a body, also under ``if`` and ``try``."""
    found: list[ast.AST] = []
    for node in body:
        if isinstance(node, _DEFINITIONS):
            if node.name == name:
                found.append(node)
        elif isinstance(node, (ast.If, ast.Try)):
            handlers = [s for h in getattr(node, "handlers", ()) for s in h.body]
            final = getattr(node, "finalbody", [])
            found += _named([*node.body, *handlers, *node.orelse, *final], name)
    return found


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def code_fingerprint(directory: Path, name: str) -> str | None:
    """The fingerprint of a method's own source.

    Args:
        directory: The folder of the package.
        name: The qualified name, starting with the package.

    Returns:
        A short hash, the same for other comments, formatting and docstrings; ``None`` if
        the source has no such definition.
    """
    path, parts = directory, name.split(".")[1:]
    while parts and (path / parts[0]).is_dir():
        path /= parts.pop(0)
    if parts and (path / f"{parts[0]}.py").is_file():
        path /= f"{parts.pop(0)}.py"
    else:
        path /= "__init__.py"
    if not parts or not path.is_file():
        return None
    nodes: list[ast.AST] = [_tree(path, path.stat().st_mtime_ns)]
    for part in parts:
        nodes = [
            found for node in nodes for found in _named(getattr(node, "body", ()), part)
        ]
    if not nodes:
        return None
    return _hash("\n".join(map(_own_code, nodes)))


def card_fingerprint(card: Mapping[str, Any]) -> str:
    """The fingerprint of a card (``MethodCard.to_dict()``), empty fields left out."""
    fields = {key: card[key] for key in FIELDS if card.get(key) not in (None, [], {})}
    return _hash(json.dumps(fields, sort_keys=True))


def read(directory: Path) -> dict[str, dict[str, Any]]:
    """The records of a package by qualified name; empty without the file."""
    path = directory / FILE
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write(directory: Path, records: Mapping[str, Mapping[str, Any]]) -> None:
    """Write the records, one line per card so that branches merge."""
    lines = [
        f"  {json.dumps(name)}: {json.dumps(records[name], sort_keys=True)}"
        for name in sorted(records)
    ]
    text = "{\n" + ",\n".join(lines) + "\n}\n"
    (directory / FILE).write_text(text, encoding="utf-8")


def state(
    record: Mapping[str, Any] | None, code: str | None, card: str
) -> tuple[dict[str, str], bool]:
    """What a record still says about a method.

    Args:
        record: The record of the card, ``None`` if there is none.
        code: The fingerprint of the code now.
        card: The fingerprint of the card now.

    Returns:
        The evidence by claim, empty when the code or the card changed; and whether the
        code changed while the card did not.
    """
    if record is None or code is None:
        return {}, False
    same_code, same_card = record["code"] == code, record["card"] == card
    evidence = dict(record["evidence"]) if same_code and same_card else {}
    return evidence, same_card and not same_code


@lru_cache(maxsize=32)
def _read_cached(directory: Path) -> dict[str, dict[str, Any]]:
    return read(directory)


def evidence(name: str) -> dict[str, str]:
    """What backs the claims of a card of an imported package.

    Args:
        name: The qualified name of the method.

    Returns:
        The evidence by claim, such as ``{"equations.update": "rule"}``.

    Raises:
        LookupError: If no such method is registered.
    """
    from methodcard.registry import entries

    package = name.split(".", 1)[0]
    try:
        card = entries(package)[name].card
    except KeyError:
        raise LookupError(f"{name} has no method card") from None
    file = getattr(sys.modules.get(package), "__file__", None)
    if file is None:
        return {}
    directory = Path(file).parent
    record = _read_cached(directory).get(name)
    if record is None:
        return {}
    code = code_fingerprint(directory, name)
    return state(record, code, card_fingerprint(card.to_dict()))[0]


def recorded(card: MethodCard) -> dict[str, str]:
    """The evidence of a card, empty for one whose method is not registered."""
    try:
        return evidence(card.name)
    except LookupError:
        return {}


def update(directory: Path, results: Iterable[tuple[str, str, str, bool]]) -> None:
    """Take the results of a test run into the file of a package.

    Args:
        directory: The folder of the package.
        results: For each test its card, claim (``""`` for the card itself), kind of
            evidence and whether it passed. A claim that was not tested keeps its evidence
            if neither the code nor the card changed.
    """
    from methodcard.export import export

    tested: dict[str, dict[str, str | None]] = {}
    for name, claim, kind, passed in results:
        tested.setdefault(name, {})[claim] = kind if passed else None
    old = read(directory)
    records = {}
    for card in export(directory.name, [directory.parent])["cards"]:
        name = card["name"]
        code = code_fingerprint(directory, name)
        if name in tested and code is not None:
            mark = card_fingerprint(card)
            claims = {**state(old.get(name), code, mark)[0], **tested[name]}
            kept = {key: kind for key, kind in claims.items() if key and kind}
            records[name] = {"code": code, "card": mark, "evidence": kept}
        elif name in old:
            records[name] = old[name]
    # a module that needs a missing extra is still in the source, so export has its cards
    write(directory, records)
    _read_cached.cache_clear()
