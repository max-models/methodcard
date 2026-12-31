"""Read the cards of a package statically and export them as JSON (for the docs theme)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import scope_profiler as sp

from methodcard._profiling import PROFILE_TAGS
from methodcard.evidence import card_fingerprint, code_fingerprint, read, state

#: The version of the JSON layout; the theme checks it.
SCHEMA = 1


def _objects(obj: Any) -> Iterator[Any]:
    """The object and its members, recursively, without aliases and test modules."""
    yield obj
    for member in obj.members.values():
        if member.is_alias or member.name == "tests":
            continue
        if member.is_module or member.is_class or member.is_function:
            yield from _objects(member)
        elif member.is_attribute:  # a property with a card
            yield member


@sp.profile("methodcard.export", tags=PROFILE_TAGS)
def export(package: str, search: Sequence[str | Path] = ("src",)) -> dict[str, Any]:
    """The cards of a package, read with griffe and the methodcard extension.

    Nothing is imported: this is what the API docs see.

    Args:
        package: The top-level package.
        search: Where griffe looks for it.

    Returns:
        ``{"schema", "package", "cards"}``; each card is ``MethodCard.to_dict()`` with
        ``evidence`` (what backs its claims, see :mod:`methodcard.evidence`), ``changed``
        (its code changed since then and the card did not),
        ``kind`` (``"class"``, ``"function"`` or ``"attribute"`` for a property), ``module``, ``filepath`` (relative to
        the search path) and ``lineno``.
    """
    import griffe

    from methodcard.griffe_extension import NAMESPACE, MethodcardExtension

    root = griffe.load(
        package,
        search_paths=[str(path) for path in search],
        extensions=griffe.load_extensions(MethodcardExtension()),
        docstring_parser="google",
    )
    filepath = root.filepath
    if not isinstance(filepath, Path):
        raise ValueError(f"{package} is a namespace package; give its directory")
    base = filepath.parent.parent if root.is_package else filepath.parent
    directory = base / package
    records = read(directory)
    cards = []
    for obj in _objects(root):
        data = obj.extra.get(NAMESPACE)
        if data:
            card = data["card"]
            backed, changed = state(
                records.get(card["name"]),
                code_fingerprint(directory, card["name"]),
                card_fingerprint(card),
            )
            cards.append(
                {
                    **card,
                    "evidence": backed,
                    "changed": changed,
                    "kind": data["kind"],
                    "module": obj.module.path,
                    "filepath": Path(obj.filepath).relative_to(base).as_posix(),  # type: ignore[arg-type]
                    "lineno": obj.lineno,
                }
            )
    cards.sort(key=lambda card: card["name"])
    return {"schema": SCHEMA, "package": package, "cards": cards}


def _command_export(args: argparse.Namespace) -> int:
    """Write the cards of one package."""
    data = export(args.package, args.search or ["src"])
    if args.format == "markdown":
        from methodcard.render import page

        text = page(data)
    else:
        text = json.dumps(data, indent=2) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


def _command_search(args: argparse.Namespace) -> int:
    """List the methods that match some words; 1 when there are none, as grep."""
    from methodcard.search import collect, search

    query = " ".join(args.words)
    found = search(collect(args.root), query)
    for card in found[: args.number]:
        print(f"{card['name']}\n    {card['summary']}")
    if len(found) > args.number:
        print(f"({len(found) - args.number} more: -n {len(found)})")
    if not found:
        print(f"no method matches {query!r} below {args.root}", file=sys.stderr)
    return 0 if found else 1


def _command_show(args: argparse.Namespace) -> int:
    """Print the cards with a name; 1 when there are none."""
    from methodcard.card import MethodCard
    from methodcard.render import describe
    from methodcard.search import collect, named

    found = named(collect(args.root), args.name)
    for card in found:
        print(describe(MethodCard.from_dict(card), card["evidence"]))
        print(f"  in: {card['filepath']}:{card['lineno']}")
    if not found:
        print(f"no method {args.name!r} below {args.root}", file=sys.stderr)
    return 0 if found else 1


def _command_changed(args: argparse.Namespace) -> int:
    """List the methods whose code changed and whose card did not; 1 if there are any."""
    cards = export(args.package, args.search or ["src"])["cards"]
    found = [card for card in cards if card["changed"]]
    for card in found:
        print(f"{card['name']}  {card['filepath']}:{card['lineno']}")
    if found:
        print(
            "the code of these methods changed since their cards were checked: read the"
            " cards, then run pytest --methodcard-update",
            file=sys.stderr,
        )
    return 1 if found else 0


def main(argv: Sequence[str] | None = None) -> int:
    """The ``methodcard`` command: ``export``, ``changed``, ``search`` and ``show``."""
    parser = argparse.ArgumentParser(prog="methodcard", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("export", help="write the cards of a package")
    cmd.add_argument("package")
    cmd.add_argument("--search", action="append", help="search path (default: src)")
    cmd.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help="json for the docs, markdown for one page GitHub can show",
    )
    cmd.add_argument("-o", "--output", help="the file (default: standard output)")
    cmd.set_defaults(run=_command_export)
    cmd = commands.add_parser(
        "changed", help="list the methods whose code changed and whose card did not"
    )
    cmd.add_argument("package")
    cmd.add_argument("--search", action="append", help="search path (default: src)")
    cmd.set_defaults(run=_command_changed)
    root = argparse.ArgumentParser(add_help=False)
    root.add_argument(
        "--root", default=".", help="the folder of checkouts, or one (default: .)"
    )
    cmd = commands.add_parser(
        "search", parents=[root], help="find methods by words in their cards"
    )
    cmd.add_argument("words", nargs="+")
    cmd.add_argument("-n", "--number", type=int, default=10, help="at most this many")
    cmd.set_defaults(run=_command_search)
    cmd = commands.add_parser("show", parents=[root], help="print the card of a method")
    cmd.add_argument("name", help="its qualified name, or the end of it")
    cmd.set_defaults(run=_command_show)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
