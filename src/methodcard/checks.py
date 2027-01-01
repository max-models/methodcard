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

    A vector rule is a SymPy ``Matrix`` or a tuple of expressions. The implementation
    then returns an array (or a tuple) of the same shape, or a 1-D one for a row or
    column ``Matrix``.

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
        norm: Reduces the pointwise errors that ``error`` returns to one number, per
            variable. Use a mean such as ``lambda e: np.sqrt(np.mean(e**2))``:
            ``np.linalg.norm`` grows with the number of points and lowers the order.
    """

    error: Callable[[float], Any]
    steps: Sequence[float]
    tolerance: float = 0.1
    norm: Callable[[Any], float] | None = None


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
    reduce = problem.norm or (lambda value: value)
    errors: dict[str, list[float]] = {
        key: [float(reduce(r[key] if isinstance(r, Mapping) else r)) for r in results]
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


@dataclass(frozen=True)
class ConservationProblem:
    """A test problem for a conserved quantity.

    Attributes:
        drift: The change of the quantity over a run with one step size, relative to a
            scale that is not zero (the initial energy, the sum of the absolute momenta).
        steps: The step sizes; at least two for a drift with an order.
        rtol: The round-off that ``"exact"`` allows. ``False`` asks for a drift a
            thousand times above it.
        tolerance: How far the observed order may be from the declared one.
    """

    drift: Callable[[float], float]
    steps: Sequence[float]
    rtol: float = 1e-12
    tolerance: float = 0.1


@dataclass(frozen=True)
class StabilityProblem:
    """A test problem for a stability limit.

    Attributes:
        growth: The amplitude after a run over the initial one, at one value of the
            criterion. The run has to be long enough for an instability to show just
            above the limit.
        margin: The run is tested at the limit times one minus and one plus this.
        bound: The growth up to which a run is stable.
    """

    growth: Callable[[float], float]
    margin: float = 0.02
    bound: float = 100.0


def check_conserved(problem: ConservationProblem, claim: Any) -> None:
    """Check a claim of ``conserves``: ``"exact"``, the order of the drift, or ``False``.

    Raises:
        AssertionError: If the quantity does not behave as declared.
    """
    drifts = [abs(float(problem.drift(step))) for step in problem.steps]
    if claim == "exact":
        assert max(drifts) <= problem.rtol, f"declared exact, drifts by {drifts}"
    elif claim is False:
        floor = 1e3 * problem.rtol
        assert max(drifts) > floor, f"declared not conserved, drifts by {drifts} only"
    else:
        observed = observed_order(problem.steps, drifts)
        assert abs(observed - claim) <= problem.tolerance, (
            f"the drift has the observed order {observed:.3f}, declared {claim}"
            f" (drifts {drifts})"
        )


def check_limit(problem: StabilityProblem, limit: float) -> None:
    """Check a stability limit from both sides.

    Raises:
        AssertionError: If a run just below the limit grows, or one just above does not.
    """
    with np.errstate(over="ignore", invalid="ignore"):
        below = float(problem.growth(limit * (1 - problem.margin)))
        above = float(problem.growth(limit * (1 + problem.margin)))
    assert below <= problem.bound, f"unstable below {limit}: grows by {below:.3g}"
    # an overflow (inf or nan) is an instability
    assert not above <= problem.bound, f"stable above {limit}: grows by {above:.3g}"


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


def _host(value: Any) -> Any:
    """A value of the implementation, copied from the device."""
    if hasattr(value, "detach"):  # PyTorch
        return value.detach().cpu()
    if hasattr(value, "get") and hasattr(value, "dtype"):  # CuPy
        return value.get()
    return value


def _number(value: Any) -> complex:
    """One value of the implementation as a complex number."""
    value = _host(value)
    if np.size(value) != 1:
        raise TypeError(
            f"the implementation must return one value, got shape {np.shape(value)}"
        )
    return complex(np.asarray(value).item() if np.ndim(value) else value)


def _components(value: Any, shape: tuple[int, ...]) -> list[complex]:
    """The components of the value of a vector rule, in row-major order."""
    value = _host(value)
    if isinstance(value, (tuple, list)):
        value = [_host(item) for item in value]
    got = np.asarray(value)
    # a row or column Matrix may come back as a 1-D array
    flat = len(shape) == 2 and 1 in shape and got.shape == (math.prod(shape),)
    if got.shape != shape and not flat:
        raise TypeError(
            f"the implementation must return shape {shape}, got {got.shape}"
        )
    return [complex(item) for item in got.ravel().tolist()]


def check_rule(
    rule: Any,
    implementation: Callable[..., Any] | None,
    *,
    samples: int = 16,
    seed: int = 0,
) -> None:
    """Compare a SymPy rule with the implementation on random inputs.

    The rule may be a vector: a SymPy ``Matrix`` or a tuple of expressions. Real and complex values are compared alike; a result on a device (CuPy, PyTorch) is
    copied to the host.

    Args:
        rule: A :class:`Rule`, or a bare SymPy expression, ``Matrix`` or tuple.
        implementation: The function used when the rule names none.
        samples: The number of random input sets.
        seed: The seed of the random inputs.

    Raises:
        TypeError: If there is nothing to call, or it returns another shape than the
            rule's (one value for a scalar rule).
        ValueError: If an integer symbol has no integer in its range, or ``integers``
            names an unknown symbol.
        AssertionError: If the values differ by more than the rule's tolerance.
    """
    import sympy

    rule = rule if isinstance(rule, Rule) else Rule(rule)
    call = rule.implementation or implementation
    if call is None or inspect.isclass(call):
        raise TypeError("a rule on a class needs Rule(expr, implementation=...)")
    shape: tuple[int, ...] | None = None
    parts: list[Any]
    if isinstance(rule.expr, (tuple, list, sympy.Tuple)):
        parts = [sympy.sympify(part) for part in rule.expr]
        shape = (len(parts),)
    elif isinstance(rule.expr, sympy.MatrixBase):
        parts = list(rule.expr)  # pyright: ignore[reportArgumentType]
        shape = rule.expr.shape
    else:
        parts = [rule.expr]
    free = set().union(*(part.free_symbols for part in parts))
    symbols = sorted(free, key=lambda symbol: symbol.name)
    names = [symbol.name for symbol in symbols]
    integers = {symbol.name for symbol in symbols if symbol.is_integer}
    unknown = set(rule.integers) - set(names) - set(rule.ranges)
    if unknown:
        raise ValueError(f"integers names unknown symbols: {sorted(unknown)}")
    integers.update(rule.integers)
    # mpmath (a SymPy dependency) has every special function (erf, ...); point by point
    expected = [sympy.lambdify(symbols, part, modules="mpmath") for part in parts]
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
            [complex(part(*(inputs[name][i] for name in names))) for part in expected]
            for i in range(samples)
        ]
    )
    values = [
        call(**others, **{name: inputs[name][i] for name in passed})
        for i in range(samples)
    ]
    got = np.array(
        [
            [_number(value)] if shape is None else _components(value, shape)
            for value in values
        ]
    )
    if not (np.imag(want).any() or np.imag(got).any()):
        want, got = np.real(want), np.real(got)
    np.testing.assert_allclose(got, want, rtol=rule.rtol, atol=rule.atol)
