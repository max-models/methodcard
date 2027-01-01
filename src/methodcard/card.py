"""The method card: the math a numerical method declares, and its validation."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

#: The metadata fields, in the order the cards show them. All are literals (strings,
#: numbers, dicts and tuples of them), so the docs can read them without importing the code.
FIELDS = (
    "equations",
    "order",
    "assumptions",
    "references",
    "lean_theorems",
    "components",
    "supports",
    "conserves",
    "limits",
    "proofs",
)

_KEY = re.compile(r"^[a-z][a-z0-9_]*$")
_PROOF = re.compile(r"^[A-Z]{2}-\d+$")


def _strings(name: str, value: Any, owner: str) -> tuple[str, ...]:
    """Check a sequence of strings and return it as a tuple."""
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise TypeError(f"{owner}: {name} must be a tuple of strings, got {value!r}")
    if not all(isinstance(item, str) and item for item in value):
        raise TypeError(f"{owner}: {name} must hold non-empty strings, got {value!r}")
    return tuple(value)


def _key(name: str, key: Any, owner: str) -> str:
    """Check a snake_case key of ``equations`` or ``order``."""
    if not isinstance(key, str) or not _KEY.match(key):
        raise TypeError(f"{owner}: {name} keys must be snake_case strings, got {key!r}")
    return key


def _order(value: Any, owner: str) -> int | dict[str, int] | None:
    """Check an order of accuracy: ``None``, a positive integer, or one per variable."""
    if value is None:
        return None
    if isinstance(value, Mapping):
        if not value:
            raise TypeError(f"{owner}: order must not be an empty dict")
        return {
            _key("order", key, owner): _order(item, owner)
            for key, item in value.items()
        }  # type: ignore[misc]
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise TypeError(f"{owner}: order must be a positive integer, got {value!r}")
    return value


def _supports(value: Any, owner: str) -> dict[str, Any]:
    """Check what a method supports: a bool, an integer, a string or a tuple of them by key."""
    if not isinstance(value, Mapping):
        raise TypeError(f"{owner}: supports must be a dict, got {value!r}")
    checked: dict[str, Any] = {}
    for key, item in value.items():
        _key("supports", key, owner)
        several = isinstance(item, (tuple, list))
        for part in item if several else (item,):
            if not isinstance(part, (bool, int, str)) or part == "":
                raise TypeError(
                    f"{owner}: supports[{key!r}] must be a bool, an integer, a string or"
                    f" a tuple of them, got {item!r}"
                )
        checked[key] = tuple(item) if several else item
    return checked


def _conserves(value: Any, owner: str) -> dict[str, Any]:
    """Check what a method conserves: ``"exact"``, the order of the drift, or ``False``."""
    if not isinstance(value, Mapping):
        raise TypeError(f"{owner}: conserves must be a dict, got {value!r}")
    for key, item in value.items():
        _key("conserves", key, owner)
        order = isinstance(item, int) and not isinstance(item, bool) and item > 0
        if not (item == "exact" or item is False or order):
            raise TypeError(
                f'{owner}: conserves[{key!r}] must be "exact", the order of its drift'
                f" (a positive integer) or False, got {item!r}"
            )
    return dict(value)


def _limits(value: Any, owner: str) -> dict[str, float]:
    """Check stability limits: a positive number by criterion."""
    if not isinstance(value, Mapping):
        raise TypeError(f"{owner}: limits must be a dict, got {value!r}")
    checked = {}
    for key, item in value.items():
        _key("limits", key, owner)
        number = isinstance(item, (int, float)) and not isinstance(item, bool)
        if not number or not 0 < item < float("inf"):
            raise TypeError(
                f"{owner}: limits[{key!r}] must be a positive number, got {item!r}"
            )
        checked[key] = float(item)
    return checked


def _proofs(value: Any, owner: str) -> dict[str, str]:
    """Check the proofs: the statement by the ID of the catalogue, such as ``PU-04``."""
    if not isinstance(value, Mapping):
        raise TypeError(f"{owner}: proofs must be a dict, got {value!r}")
    for key, item in value.items():
        if not isinstance(key, str) or not _PROOF.match(key):
            raise TypeError(f"{owner}: proofs keys must be like PU-04, got {key!r}")
        if not isinstance(item, str) or not item:
            raise TypeError(f"{owner}: proofs[{key!r}] must say what is proved")
    return dict(value)


@dataclass(frozen=True)
class MethodCard:
    """The math of one numerical method.

    Build it with :meth:`MethodCard.build`, which validates the fields; the mixin
    :class:`~methodcard.NumericalMethod` and the decorator :func:`~methodcard.method`
    do that for you.

    Attributes:
        name: The qualified name, ``<module>.<qualname>``.
        equations: Named LaTeX equations, e.g. ``{"update": r"x^{n+1} = x^n"}``.
        order: The expected order of accuracy, one per variable if they differ.
        assumptions: Preconditions in plain words, such as ``"uniform grid"``.
        references: Papers or textbook sections.
        lean_theorems: Fully qualified names of Lean theorems about the scheme.
        components: For a composite scheme, the qualified names of its parts.
        supports: What the method takes, by key, such as ``{"dimensions": ("1D", "2D"),
            "magnetic_field": True}``. Each package chooses its keys, and tests its claims.
        conserves: Conserved quantities by key: ``"exact"`` (to round-off), the order in
            the step with which the drift vanishes, or ``False`` for one that drifts.
        limits: The largest stable value of a criterion, such as
            ``{"plasma_frequency": 2.0}`` for ``omega_p dt < 2``.
        proofs: What is proved about the scheme, by the ID of the proof (see
            :mod:`methodcard.proofs`).
        summary: The first line of the docstring.
    """

    name: str
    equations: dict[str, str]
    order: int | dict[str, int] | None = None
    assumptions: tuple[str, ...] = ()
    references: tuple[str, ...] = ()
    lean_theorems: tuple[str, ...] = ()
    components: tuple[str, ...] = ()
    supports: dict[str, Any] = field(default_factory=dict)
    conserves: dict[str, Any] = field(default_factory=dict)
    limits: dict[str, float] = field(default_factory=dict)
    proofs: dict[str, str] = field(default_factory=dict)
    summary: str = ""

    @classmethod
    def build(
        cls,
        name: str,
        *,
        equations: Mapping[str, str],
        order: int | Mapping[str, int] | None = None,
        assumptions: Sequence[str] = (),
        references: Sequence[str] = (),
        lean_theorems: Sequence[str] = (),
        components: Sequence[str] = (),
        supports: Mapping[str, Any] | None = None,
        conserves: Mapping[str, Any] | None = None,
        limits: Mapping[str, float] | None = None,
        proofs: Mapping[str, str] | None = None,
        summary: str = "",
    ) -> MethodCard:
        """Validate the fields and build the card.

        Args:
            name: The qualified name of the method.
            equations: Named LaTeX equations; at least one.
            order: The order of accuracy, an integer or one per variable.
            assumptions: Preconditions in plain words.
            references: Papers or textbook sections.
            lean_theorems: Qualified names of Lean theorems.
            components: Qualified names of the methods a composite scheme is built from.
            supports: What the method takes: a bool, an integer, a string or a tuple of
                them by snake_case key.
            conserves: ``"exact"``, the order of the drift or ``False``, by quantity.
            limits: The largest stable value by criterion.
            proofs: What is proved, by the ID of the proof.
            summary: The first line of the docstring.

        Returns:
            The card.

        Raises:
            TypeError: If a field has the wrong type, or ``equations`` is empty.
        """
        if not isinstance(equations, Mapping) or not equations:
            raise TypeError(f"{name}: equations must be a non-empty dict")
        checked = {}
        for key, tex in equations.items():
            if not isinstance(tex, str) or not tex.strip():
                raise TypeError(f"{name}: equation {key!r} must be a LaTeX string")
            checked[_key("equations", key, name)] = tex.strip()
        return cls(
            name=name,
            equations=checked,
            order=_order(order, name),
            assumptions=_strings("assumptions", assumptions, name),
            references=_strings("references", references, name),
            lean_theorems=_strings("lean_theorems", lean_theorems, name),
            components=_strings("components", components, name),
            supports=_supports({} if supports is None else supports, name),
            conserves=_conserves({} if conserves is None else conserves, name),
            limits=_limits({} if limits is None else limits, name),
            proofs=_proofs({} if proofs is None else proofs, name),
            summary=summary,
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MethodCard:
        """Rebuild a card from :meth:`to_dict`, e.g. from the JSON export."""
        fields = {key: data[key] for key in (*FIELDS, "summary") if key in data}
        return cls.build(data["name"], **fields)

    def to_dict(self) -> dict[str, Any]:
        """The card as plain JSON-ready data (tuples become lists)."""
        data = asdict(self)
        for key in ("assumptions", "references", "lean_theorems", "components"):
            data[key] = list(data[key])
        data["supports"] = {
            key: list(item) if isinstance(item, tuple) else item
            for key, item in self.supports.items()
        }
        return data

    def _repr_markdown_(self) -> str:
        from methodcard.evidence import recorded
        from methodcard.render import markdown

        return markdown(self, title=True, evidence=recorded(self))

    def _repr_latex_(self) -> str:
        from methodcard.render import latex

        return latex(self)
