"""Render a card: Markdown with ``$$`` math (docs, Jupyter), LaTeX and plain text."""

from __future__ import annotations

import re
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


def markdown(card: MethodCard, *, title: bool = False) -> str:
    """The card as Markdown, with each equation in a ``$$`` block.

    Args:
        card: The card.
        title: Start with the method's name and summary (for Jupyter), rather than
            the section heading of a docstring.

    Returns:
        The Markdown text.
    """
    if title:
        short = card.name.rsplit(".", 1)[-1]
        lines = [f"**{short}**" + (f": {card.summary}" if card.summary else ""), ""]
    else:
        lines = [f"**{SECTION}**", ""]
    for name, tex in card.equations.items():
        lines += [f"*{name.replace('_', ' ')}*", "", "$$", tex, "$$", ""]
    if card.order is not None:
        lines += [f"Order of accuracy: {order_text(card.order)}.", ""]
    for label, items in (
        ("Supports", _supports(card)),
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


def describe(card: MethodCard) -> str:
    """A plain-text summary for terminals."""
    lines = [card.name + (f": {card.summary}" if card.summary else "")]
    width = max(len(name) for name in card.equations)
    lines += [f"  {name:<{width}}  {tex}" for name, tex in card.equations.items()]
    if card.order is not None:
        lines.append(f"  order: {order_text(card.order)}")
    for label, items in (
        ("supports", _supports(card)),
        ("assumes", card.assumptions),
        ("see", card.references),
        ("built from", card.components),
        ("lean", card.lean_theorems),
    ):
        if items:
            lines.append(f"  {label}: " + "; ".join(items))
    return "\n".join(lines)


def _github(text: str) -> str:
    """Inline math as GitHub shows it reliably: ``$`x`$``, also next to punctuation."""
    return re.sub(r"(``[^`]+``|`[^`]+`)|\$([^$`]+)\$", _inline, text)


def _inline(match: re.Match[str]) -> str:
    """A code span as it is, a formula in GitHub's own delimiters."""
    return match[1] or f"$`{match[2]}`$"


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
            title = card["name"].removeprefix(f"{module}.")
            lines += [f"### {title}", ""]
            if card["summary"]:
                lines += [_github(card["summary"]), ""]
            for key, tex in card["equations"].items():
                lines += [f"*{key.replace('_', ' ')}*", "", "```math", tex, "```", ""]
            facts = []
            if card["order"] is not None:
                facts.append(f"- Order of accuracy: {order_text(card['order'])}")
            facts += [
                f"- Supports {key.replace('_', ' ')}: {supports_text(value)}"
                for key, value in card["supports"].items()
            ]
            facts += [f"- Assumes: {_github(item)}" for item in card["assumptions"]]
            facts += [f"- Built from `{item}`" for item in card["components"]]
            facts += [f"- See {_github(item)}" for item in card["references"]]
            if facts:
                lines += [*facts, ""]
    return "\n".join(lines).rstrip() + "\n"
