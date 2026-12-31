"""Render a card: Markdown with ``$$`` math (docs, Jupyter), LaTeX and plain text."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from methodcard.card import MethodCard

#: The heading of the section appended to a docstring.
SECTION = "Numerics"


def order_text(order: int | dict[str, int] | None) -> str:
    """The order of accuracy in words: ``"2"`` or ``"x: 2, v: 1"``."""
    if order is None:
        return ""
    if isinstance(order, dict):
        return ", ".join(f"{key}: {value}" for key, value in order.items())
    return str(order)


def supports_text(value: object) -> str:
    """What is supported, in words: ``"yes"``, ``"no"`` or ``"1D, 2D"``."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (tuple, list)):
        return ", ".join(supports_text(item) for item in value) or "none"
    return str(value)


def _supports(card: MethodCard) -> tuple[str, ...]:
    """One ``key: value`` line for each thing the card declares."""
    return tuple(
        f"{key.replace('_', ' ')}: {supports_text(value)}"
        for key, value in card.supports.items()
    )


def conserves_text(value: object) -> str:
    """How well a quantity is conserved, in words."""
    if value is False:
        return "not conserved"
    return "exact" if value == "exact" else f"drift of order {value}"


#: What the kinds of evidence mean, in words.
EVIDENCE = {
    "rule": "checked by a SymPy rule",
    "measured": "measured",
    "tested": "tested",
    "lean": "proof, checked by Lean",
    "lean in part": "proof, checked by Lean in part",
    "reviewed": "proof, reviewed",
    "not reviewed": "proof, not reviewed",
}


def _words(key: str) -> str:
    return key.replace("_", " ")


def claims(card: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """What a card conserves, its stability limits and proofs.

    Args:
        card: The card, as ``MethodCard.to_dict()`` gives it.

    Returns:
        For each the group (``"Conserves"``), the claim as the evidence names it
        (``"conserves.energy"``) and the text (``"energy: exact"``).
    """
    lines = [
        ("Conserves", f"conserves.{key}", f"{_words(key)}: {conserves_text(value)}")
        for key, value in card.get("conserves", {}).items()
    ]
    lines += [
        ("Stable up to", f"limits.{key}", f"{_words(key)}: {value:g}")
        for key, value in card.get("limits", {}).items()
    ]
    lines += [
        ("Proved", f"proofs.{key}", f"{key}: {text}")
        for key, text in card.get("proofs", {}).items()
    ]
    return lines


def _backed(evidence: Mapping[str, str], claim: str) -> str:
    """The evidence of a claim in brackets, or nothing."""
    return f" ({EVIDENCE[evidence[claim]]})" if claim in evidence else ""


def _grouped(
    card: Mapping[str, Any], evidence: Mapping[str, str] | None = None
) -> list[tuple[str, tuple[str, ...]]]:
    """The lines of `claims` by group, with their evidence."""
    groups: dict[str, tuple[str, ...]] = {}
    for group, claim, text in claims(card):
        line = text + _backed(evidence or {}, claim)
        groups[group] = (*groups.get(group, ()), line)
    return list(groups.items())


def markdown(
    card: MethodCard,
    *,
    title: bool = False,
    evidence: Mapping[str, str] | None = None,
) -> str:
    """The card as Markdown, with each equation in a ``$$`` block.

    Args:
        card: The card.
        title: Start with the method's name and summary (for Jupyter), rather than
            the section heading of a docstring.
        evidence: What backs its claims (see :mod:`methodcard.evidence`), if known.

    Returns:
        The Markdown text.
    """
    evidence = evidence or {}
    if title:
        short = card.name.rsplit(".", 1)[-1]
        lines = [f"**{short}**" + (f": {card.summary}" if card.summary else ""), ""]
    else:
        lines = [f"**{SECTION}**", ""]
    for name, tex in card.equations.items():
        backed = _backed(evidence, f"equations.{name}")
        lines += [f"*{_words(name)}*{backed}", "", "$$", tex, "$$", ""]
    if card.order is not None:
        order = f"{order_text(card.order)}{_backed(evidence, 'order')}"
        lines += [f"Order of accuracy: {order}.", ""]
    for label, items in (
        ("Supports", _supports(card)),
        *_grouped(card.to_dict(), evidence),
        ("Assumptions", card.assumptions),
        ("References", card.references),
        ("Built from", tuple(f"`{name}`" for name in card.components)),
        ("Lean theorems", tuple(f"`{name}`" for name in card.lean_theorems)),
    ):
        if items:
            lines += [f"{label}:", "", *(f"- {item}" for item in items), ""]
    return "\n".join(lines).rstrip() + "\n"


def latex(card: MethodCard) -> str:
    """All equations of the card in one ``aligned`` display block."""
    rows = r" \\ ".join(card.equations.values())
    return f"$$\\begin{{aligned}}{rows}\\end{{aligned}}$$"


def describe(card: MethodCard, evidence: Mapping[str, str] | None = None) -> str:
    """A plain-text summary for terminals.

    Args:
        card: The card.
        evidence: What backs its claims (see :mod:`methodcard.evidence`), if known.

    Returns:
        The text.
    """
    evidence = evidence or {}
    lines = [card.name + (f": {card.summary}" if card.summary else "")]
    width = max(len(name) for name in card.equations)
    lines += [
        f"  {name:<{width}}  {tex}{_backed(evidence, f'equations.{name}')}"
        for name, tex in card.equations.items()
    ]
    if card.order is not None:
        order = order_text(card.order)
        lines.append(f"  order: {order}{_backed(evidence, 'order')}")
    for label, items in (
        ("supports", _supports(card)),
        *(
            (label.lower(), items)
            for label, items in _grouped(card.to_dict(), evidence)
        ),
        ("assumes", card.assumptions),
        ("see", card.references),
        ("built from", card.components),
        ("lean", card.lean_theorems),
    ):
        if items:
            lines.append(f"  {label}: " + "; ".join(items))
    return "\n".join(lines)


def _inline(match: re.Match[str]) -> str:
    """A code span as it is, a formula in GitHub's own delimiters."""
    return match[1] or f"$`{match[2]}`$"


def _github(text: str) -> str:
    """Inline math as GitHub shows it reliably: ``$`x`$``, also next to punctuation."""
    return re.sub(r"(``[^`]+``|`[^`]+`)|\$([^$`]+)\$", _inline, text)


def page(data: dict[str, Any]) -> str:
    """All cards of a package as one Markdown page for GitHub, by module.

    Args:
        data: What `methodcard.export.export` returns.

    Returns:
        The page: a heading per module and per method, equations in ``math`` blocks.
    """
    modules: dict[str, list[dict[str, Any]]] = {}
    for card in data["cards"]:
        modules.setdefault(card["module"], []).append(card)
    lines = [f"# {data['package']}: the equations", ""]
    for module, cards in sorted(modules.items()):
        lines += [f"## {module}", ""]
        for card in cards:
            evidence = card["evidence"]
            title = card["name"].removeprefix(f"{module}.")
            lines += [f"### {title}", ""]
            if card["summary"]:
                lines += [_github(card["summary"]), ""]
            for key, tex in card["equations"].items():
                lines += [
                    f"*{_words(key)}*{_backed(evidence, f'equations.{key}')}",
                    *("", "```math", tex, "```", ""),
                ]
            facts = []
            if card["order"] is not None:
                order = order_text(card["order"])
                facts.append(
                    f"- Order of accuracy: {order}{_backed(evidence, 'order')}"
                )
            facts += [
                f"- Supports {key.replace('_', ' ')}: {supports_text(value)}"
                for key, value in card["supports"].items()
            ]
            facts += [
                f"- {group}: {_github(line)}"
                for group, items in _grouped(card, evidence)
                for line in items
            ]
            facts += [f"- Assumes: {_github(item)}" for item in card["assumptions"]]
            facts += [f"- Built from `{item}`" for item in card["components"]]
            facts += [f"- See {_github(item)}" for item in card["references"]]
            if facts:
                lines += [*facts, ""]
    return "\n".join(lines).rstrip() + "\n"
