"""Orders of convergence and SymPy rules."""

import cmath
import math

import numpy as np
import pytest
import sympy

from methodcard import ConvergenceProblem, Rule, observed_order
from methodcard.checks import _accepts, check_order, check_rule

x, y = sympy.symbols("x y")


def test_observed_order():
    steps = [0.1, 0.05, 0.025]
    assert observed_order(steps, [3 * h**2 for h in steps]) == pytest.approx(2.0)
    with pytest.raises(ValueError, match="at least two"):
        observed_order([0.1], [0.1])
    with pytest.raises(ValueError, match="positive"):
        observed_order([0.1, 0.05], [0.0, 1.0])


def test_check_order_single_and_per_variable():
    first = ConvergenceProblem(lambda h: h, steps=(0.1, 0.05))
    assert check_order(first, 1) == {"order": pytest.approx(1.0)}
    both = ConvergenceProblem(lambda h: {"x": h**2, "v": h}, steps=(0.1, 0.05))
    assert check_order(both, {"x": 2, "v": 1}) == {
        "x": pytest.approx(2),
        "v": pytest.approx(1),
    }
    with pytest.raises(AssertionError, match="v: observed order 1.000, declared 2"):
        check_order(both, {"x": 2, "v": 2})


def test_check_order_tolerance():
    loose = ConvergenceProblem(lambda h: h**1.3, steps=(0.1, 0.05), tolerance=0.5)
    check_order(loose, 1)
    with pytest.raises(AssertionError):
        check_order(ConvergenceProblem(lambda h: h**1.3, steps=(0.1, 0.05)), 1)


def test_check_rule():
    check_rule(x * y, lambda x, y: x * y)
    check_rule(Rule(x - y, ranges={"x": (5, 6)}), lambda x, y: x - y)
    check_rule(Rule(x**2, implementation=lambda x: x * x), None)
    check_rule(sympy.Integer(3), lambda: 3.0)
    check_rule(sympy.erf(x), lambda x: __import__("math").erf(x))
    with pytest.raises(AssertionError):
        check_rule(x * y, lambda x, y: x * y * (1 + 1e-6))
    with pytest.raises(TypeError, match="needs Rule"):
        check_rule(x, None)
    with pytest.raises(TypeError, match="needs Rule"):
        check_rule(x, int)


def test_rule_atol():
    noisy = Rule(x - x, implementation=lambda: 1e-13)
    with pytest.raises(AssertionError):
        check_rule(noisy, None)
    check_rule(Rule(x - x, implementation=lambda: 1e-13, atol=1e-12), None)
    with pytest.raises(AssertionError):
        check_rule(Rule(x - x, implementation=lambda: 1e-11, atol=1e-12), None)


def test_rule_fixed():
    seen = []

    def power(x, y, name, table):
        seen.append((y, name, table))
        return x**y

    rule = Rule(x**y, power, fixed={"y": 3, "name": "cubic", "table": [1, 2]})
    check_rule(rule, None)
    assert seen == [(3, "cubic", [1, 2])] * 16
    with pytest.raises(AssertionError):
        check_rule(Rule(x**y, lambda x, y: x**2, fixed={"y": 3}), None)
    with pytest.raises(TypeError, match="unexpected keyword"):
        check_rule(Rule(x, lambda x: x, fixed={"nmae": 1}), None)


@pytest.mark.parametrize("sampled", [{"ranges": {"x": (0, 1)}}, {"integers": ("x",)}])
def test_a_symbol_is_fixed_or_sampled(sampled):
    with pytest.raises(ValueError, match=r"at once: \['x'\]"):
        Rule(x * y, fixed={"x": 1.0}, **sampled)


def test_rule_integers():
    n = sympy.Symbol("n", integer=True)
    m = sympy.Symbol("m")
    seen = set()

    def call(n, m):
        assert type(n) is int and type(m) is int
        seen.add((n, m))
        return n * m

    check_rule(Rule(n * m, call, {"n": (1, 3), "m": (-1, 1)}, integers=("m",)), None)
    assert {n for n, _ in seen} == {1, 2, 3}  # both ends included
    assert {m for _, m in seen} == {-1, 0, 1}
    check_rule(sympy.factorial(n), lambda n: [1, 1, 2][n])  # 1 or 2 in (0.5, 2)
    with pytest.raises(ValueError, match="n: no integer in the range"):
        check_rule(Rule(n, ranges={"n": (0.2, 0.8)}), lambda n: n)
    with pytest.raises(ValueError, match=r"unknown symbols: \['k'\]"):
        check_rule(Rule(x, integers=("k",)), lambda x: x)
    with pytest.raises(TypeError, match="collection of names"):
        Rule(n, integers="n")


def test_rule_samples_a_symbol_that_cancels():
    offsets = []

    def distance(x, y, shift):
        offsets.append(shift)
        return (x + shift) - (y + shift)

    ranges = {"shift": (10.0, 20.0)}
    check_rule(Rule(x - y, distance, ranges, rtol=1e-9, atol=1e-12), None)
    assert len(set(offsets)) == 16
    assert all(10 <= shift <= 20 for shift in offsets)
    steps = []
    kwargs = Rule(
        x, lambda x, **more: steps.append(more["k"]) or x, {"k": (1, 9)}, integers=["k"]
    )
    check_rule(kwargs, None)
    assert all(type(k) is int for k in steps) and len(set(steps)) > 3


def test_a_range_the_implementation_does_not_take_is_left_out():
    shared = {"x": (1, 2), "other": (3, 4)}  # one table of ranges for several rules
    check_rule(Rule(x**2, ranges=shared), lambda x: x * x)


def test_rule_complex_values():
    z = sympy.Symbol("z")
    ranges = {"z": (-1 - 2j, 3 + 1j)}
    seen = []

    def square(z):
        seen.append(z)
        return z * z

    check_rule(Rule(z**2, square, ranges), None)
    assert all(-1 <= v.real <= 3 and -2 <= v.imag <= 1 for v in seen)
    check_rule(sympy.exp(sympy.I * x), lambda x: cmath.exp(1j * x))
    check_rule(sympy.sqrt(-x), lambda x: 1j * math.sqrt(x))
    with pytest.raises(AssertionError):  # the conjugate has the same real part
        check_rule(sympy.exp(sympy.I * x), lambda x: cmath.exp(-1j * x))
    with pytest.raises(AssertionError):
        check_rule(x, lambda x: x * (1 + 1e-3j))


class CupyLike:
    """An array on a device: NumPy may not convert it, only ``get`` copies it."""

    def __init__(self, value):
        self.value = np.asarray(value)
        self.dtype = self.value.dtype

    def __array__(self, *args, **kwargs):
        raise TypeError("implicit conversion to a NumPy array is not allowed")

    def get(self):
        return self.value


class TorchLike(CupyLike):
    """The same with PyTorch's way to the host."""

    get = None

    def detach(self):
        return self

    def cpu(self):
        return self.value


@pytest.mark.parametrize("array", [np.asarray, CupyLike, TorchLike])
@pytest.mark.parametrize("wrap", [lambda value: value, lambda value: [value]])
def test_rule_device_arrays(array, wrap):
    check_rule(x * y, lambda x, y: array(wrap(x * y)))
    with pytest.raises(AssertionError):
        check_rule(x * y, lambda x, y: array(wrap(x + y)))
    with pytest.raises(TypeError, match=r"one value, got shape \(2,\)"):
        check_rule(x, lambda x: array([x, x]))


def test_a_builtin_without_a_signature_gets_no_cancelled_symbol():
    assert not _accepts(max, "x")


@pytest.mark.parametrize(
    "rule",
    [sympy.Matrix([x * y, x - y]), (x * y, x - y), sympy.Tuple(x * y, x - y)],
)
def test_vector_rule(rule):
    check_rule(rule, lambda x, y: np.array([x * y, x - y]))
    check_rule(rule, lambda x, y: (x * y, x - y))
    with pytest.raises(AssertionError):
        check_rule(rule, lambda x, y: np.array([x * y, x - y + 1e-3]))


def test_vector_rule_shapes():
    column = sympy.Matrix([x, x])
    check_rule(column, lambda x: np.array([[x], [x]]))
    check_rule(sympy.Matrix([[x, x]]), lambda x: np.array([x, x]))
    check_rule(sympy.Matrix([[x, y], [0, x]]), lambda x, y: np.array([[x, y], [0, x]]))
    check_rule(sympy.Matrix([x]), lambda x: np.array([x]))
    # a scalar would broadcast against equal components
    with pytest.raises(TypeError, match=r"shape \(2, 1\), got \(\)"):
        check_rule(column, lambda x: x)
    with pytest.raises(TypeError, match="shape"):
        check_rule(column, lambda x: np.array([x, x, x]))
    with pytest.raises(TypeError, match="shape"):
        check_rule(sympy.Matrix([[x, x], [x, x]]), lambda x: np.full(4, x))
    with pytest.raises(TypeError, match="shape"):
        check_rule((x, x), lambda x: np.array([[x], [x]]))
    with pytest.raises(TypeError, match="one value"):
        check_rule(x, lambda x: np.array([x, x]))


def test_vector_rule_from_a_device():
    class Device:
        dtype = float

        def __init__(self, value):
            self.value = value

        def get(self):
            return np.asarray(self.value)

    check_rule((x, 2 * x), lambda x: Device([x, 2 * x]))
    check_rule((x, 2 * x), lambda x: (Device(x), Device(2 * x)))


def test_convergence_norm():
    def error(h):
        points = np.arange(0, 1, h)
        return h**2 * (1 + points)

    def rms(values):
        return np.sqrt(np.mean(values**2))

    problem = ConvergenceProblem(error, steps=(1 / 64, 1 / 128), norm=rms)
    assert check_order(problem, 2)["order"] == pytest.approx(2, abs=0.01)
    both = ConvergenceProblem(
        lambda h: {"u": error(h), "v": error(h) * h}, problem.steps, norm=rms
    )
    assert check_order(both, {"u": 2, "v": 3}) == {
        "u": pytest.approx(2, abs=0.01),
        "v": pytest.approx(3, abs=0.01),
    }
