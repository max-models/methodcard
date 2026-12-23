"""The checks behind the generated tests: SymPy rules and orders of convergence."""

from __future__ import annotations

import inspect
import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass(frozen=True)
class Rule:
    """A SymPy rule checked against the implementation on random inputs.

    The implementation is called with keyword arguments named after the rule's free
    symbols. A bare SymPy expression in ``symbolic`` stands for ``Rule(expr)``; on a
    function, its symbols are then named after the function's parameters.

    Attributes:
        expr: The SymPy expression.
        implementation: Called with the symbols as keywords; the decorated function
            if left out.
        ranges: Sampling intervals by symbol name; ``(0.5, 2)`` for the others. Complex
            ends sample the rectangle between them. A name that is not in the expression
            (a symbol that cancels) is sampled too, and passed to an implementation that
            takes it.
        rtol: The relative tolerance of the comparison.
        atol: The absolute tolerance, for a rule that is zero (an identity, say).
        fixed: Arguments held at one value, by name: symbols of the expression, or
            other arguments of the implementation, which may be of any type.
        integers: Names sampled as integers, both ends of the range included. A SymPy
            symbol with ``integer=True`` needs no entry here.

    Raises:
        ValueError: If ``fixed`` and ``ranges`` or ``integers`` name the same symbol.
    """

    expr: Any
    implementation: Callable[..., Any] | None = None
    ranges: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    rtol: float = 1e-10
    atol: float = 0.0
    fixed: Mapping[str, Any] = field(default_factory=dict)
    integers: Collection[str] = ()

    def __post_init__(self) -> None:
        """Refuse a symbol that is both fixed and sampled."""
        if isinstance(self.integers, str):
            raise TypeError("integers must be a collection of names, not a string")
        both = sorted(set(self.fixed) & (set(self.ranges) | set(self.integers)))
        if both:
            raise ValueError(f"fixed and sampled (ranges, integers) at once: {both}")


@dataclass(frozen=True)
class ConvergenceProblem:
    """A test problem: the error of a method for a sequence of step sizes.

    Attributes:
        error: The error at one step size, or the errors by variable (keys of
            ``order``).
        steps: The step sizes, at least two, best halving each time.
        tolerance: How far the observed order may be from the declared one.
    """

    error: Callable[[float], float | Mapping[str, float]]
    steps: Sequence[float]
    tolerance: float = 0.1


def observed_order(steps: Sequence[float], errors: Sequence[float]) -> float:
    """The slope of ``log(error)`` against ``log(step)``, fitted by least squares.

    Raises:
        ValueError: With fewer than two steps or a non-positive error.
    """
    h, e = np.asarray(steps, float), np.asarray(errors, float)
    if h.size < 2 or h.shape != e.shape:
        raise ValueError("need at least two steps and one error per step")
    if np.any(e <= 0) or np.any(h <= 0):
        raise ValueError(f"errors and steps must be positive, got errors {e}")
    return float(np.polyfit(np.log(h), np.log(e), 1)[0])


def check_order(
    problem: ConvergenceProblem, order: int | Mapping[str, int]
) -> dict[str, float]:
    """Check the observed orders of a problem against the declared ones.

    Args:
        problem: The test problem.
        order: The declared order, an integer or one per variable.

    Returns:
        The observed order by variable (``"order"`` for a single one).

    Raises:
        AssertionError: If an observed order differs by more than the tolerance.
    """
    results = [problem.error(step) for step in problem.steps]
    expected = order if isinstance(order, Mapping) else {"order": order}
    errors: dict[str, list[float]] = {
        key: [r[key] if isinstance(r, Mapping) else float(r) for r in results]
        for key in expected
    }
    observed = {
        key: observed_order(problem.steps, values) for key, values in errors.items()
    }
    for key, value in observed.items():
        assert abs(value - expected[key]) <= problem.tolerance, (
            f"{key}: observed order {value:.3f}, declared {expected[key]}"
            f" (errors {errors[key]})"
        )
    return observed


def _accepts(call: Callable[..., Any], name: str) -> bool:
    """Whether ``call`` takes the keyword argument ``name``."""
    try:
        parameters = inspect.signature(call).parameters
    except (TypeError, ValueError):  # a builtin without a signature
        return False
    if any(p.kind is p.VAR_KEYWORD for p in parameters.values()):
        return True
    return name in parameters and parameters[name].kind in (
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.KEYWORD_ONLY,
    )


def _sample(
    rng: np.random.Generator, name: str, ends: tuple[Any, Any], integer: bool, size: int
) -> list[Any]:
    """Random values of one symbol between ``ends``; integers as Python ones."""
    low, high = ends
    if integer:
        first, last = math.ceil(low), math.floor(high)
        if first > last:
            raise ValueError(f"{name}: no integer in the range {ends}")
        return rng.integers(first, last, size=size, endpoint=True).tolist()
    if isinstance(low, complex) or isinstance(high, complex):
        low, high = complex(low), complex(high)
        real = rng.uniform(low.real, high.real, size=size)
        return list(real + 1j * rng.uniform(low.imag, high.imag, size=size))
    return list(rng.uniform(low, high, size=size))


def _number(value: Any) -> complex:
    """One value of the implementation as a complex number, copied from the device."""
    if hasattr(value, "detach"):  # PyTorch
        value = value.detach().cpu()
    elif hasattr(value, "get") and hasattr(value, "dtype"):  # CuPy
        value = value.get()
    if np.size(value) != 1:
        raise TypeError(
            f"the implementation must return one value, got shape {np.shape(value)}"
        )
    return complex(np.asarray(value).item() if np.ndim(value) else value)


def check_rule(
    rule: Any,
    implementation: Callable[..., Any] | None,
    *,
    samples: int = 16,
    seed: int = 0,
) -> None:
    """Compare a SymPy rule with the implementation on random inputs.

    Real and complex values are compared alike; a result on a device (CuPy, PyTorch) is
    copied to the host.

    Args:
        rule: A :class:`Rule` or a bare SymPy expression.
        implementation: The function used when the rule names none.
        samples: The number of random input sets.
        seed: The seed of the random inputs.

    Raises:
        TypeError: If there is nothing to call, or it returns more than one value.
        ValueError: If an integer symbol has no integer in its range, or ``integers``
            names an unknown symbol.
        AssertionError: If the values differ by more than the rule's tolerance.
    """
    import sympy

    rule = rule if isinstance(rule, Rule) else Rule(rule)
    call = rule.implementation or implementation
    if call is None or inspect.isclass(call):
        raise TypeError("a rule on a class needs Rule(expr, implementation=...)")
    symbols = sorted(rule.expr.free_symbols, key=lambda symbol: symbol.name)
    names = [symbol.name for symbol in symbols]
    integers = {symbol.name for symbol in symbols if symbol.is_integer}
    unknown = set(rule.integers) - set(names) - set(rule.ranges)
    if unknown:
        raise ValueError(f"integers names unknown symbols: {sorted(unknown)}")
    integers.update(rule.integers)
    # mpmath (a SymPy dependency) has every special function (erf, ...); point by point
    expected = sympy.lambdify(symbols, rule.expr, modules="mpmath")
    rng = np.random.default_rng(seed)
    # the symbols of the expression first: a range more leaves their samples as they are
    cancelled = [name for name in rule.ranges if name not in names]
    inputs = {
        name: [rule.fixed[name]] * samples
        if name in rule.fixed
        else _sample(
            rng, name, rule.ranges.get(name, (0.5, 2.0)), name in integers, samples
        )
        for name in [*names, *cancelled]
    }
    passed = [name for name in inputs if name in names or _accepts(call, name)]
    others = {name: value for name, value in rule.fixed.items() if name not in names}
    want = np.array(
        [
            complex(expected(*(inputs[name][i] for name in names)))
            for i in range(samples)
        ]
    )
    got = np.array(
        [
            _number(call(**others, **{name: inputs[name][i] for name in passed}))
            for i in range(samples)
        ]
    )
    if not (np.imag(want).any() or np.imag(got).any()):
        want, got = np.real(want), np.real(got)
    np.testing.assert_allclose(got, want, rtol=rule.rtol, atol=rule.atol)
