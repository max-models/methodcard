---
title: Design
description: The card schema, how the docs and tests read it, and the rules that keep them in step.
---

Every numerical component (a scheme, an interpolator, a fit, a physics model) carries its own
math: the equations it implements, its order of accuracy, its assumptions and its sources.
That metadata lives on the code, renders in docs and Jupyter, and drives automated checks.

- **One source of truth.** Each equation is written once, on the class or function that
  implements it.
- **Discoverable.** `card(obj)` and `describe()` in a REPL, the card in Jupyter, the same math
  on the API page.
- **Testable.** Every declared property (SymPy rule, order) is checked in CI.
- **General.** Classes in any hierarchy and plain functions alike.

## Two ways to declare a card

The functional class tree of a package (`Propagator`, `Interpolator`, ...) says what a
component does. The `NumericalMethod` mixin cuts across it and only declares the math:

```python
class Drift(Propagator, NumericalMethod): ...
```

Functions, and classes that should not get the mixin, use the decorator with the same fields:

```python
@method(equations={"update": r"x^{n+1} = x^n + v^n \Delta t"})
def drift(x, v, dt): ...
```

Rules:

- The mixin holds metadata and display only: no physics, no state, no `__init__`.
- Abstract bases pass `abstract=True` (`class Scheme(NumericalMethod, abstract=True)`). A
  concrete class must declare `equations` in its own body; a subclass of a method that declares
  none is the same method and is not registered again.
- A composite scheme (leapfrog = kick + drift + kick) is a method of its own and names its parts
  in `components`.
- Tooling finds methods through the registry, `registry("mypackage")`, never through
  hand-written lists. `load("mypackage")` imports all modules (outside `tests`) to fill it.

## The fields

| Field | Type | Purpose |
| --- | --- | --- |
| `equations` | `dict[str, str]` | Required. Named LaTeX equations: `update`, `stencil`, `boundary`, ... |
| `order` | `int` or `dict[str, int]` | Expected order of accuracy, per variable if needed (`{"x": 2, "v": 2}`) |
| `assumptions` | `tuple[str, ...]` | Preconditions in plain words: `"uniform grid"`, validity ranges of a fit |
| `references` | `tuple[str, ...]` | Papers or textbook sections |
| `lean_theorems` | `tuple[str, ...]` | Qualified names of Lean theorems about the scheme |
| `components` | `tuple` | The methods a composite scheme is built from |
| `supports` | `dict[str, bool \| int \| str \| tuple]` | What the method takes, by key: `{"dimensions": ("1D", "2D"), "ranks": False}`. The package chooses the keys and tests the claims |
| `conserves` | `dict[str, "exact" \| int \| False]` | Conserved quantities: to round-off, with a drift of that order in the step, or not at all |
| `limits` | `dict[str, float]` | Stability limits: the largest stable value of each criterion, such as `{"plasma_frequency": 2.0}` for $\omega_p \Delta t < 2$. The package chooses the keys |
| `proofs` | `dict[str, str]` | Written proofs: the ID in the catalogue and what it proves, `{"PU-04": "stable for ..."}` |
| `checks` | `dict[str, callable]` | Runtime only: by key of `conserves` or `limits`, returns a `ConservationProblem` or a `StabilityProblem` |
| `symbolic` | `dict[str, sympy.Expr \| Rule]` | Runtime only: SymPy rules by equation key |
| `convergence_problem` / `problem=` | callable | Runtime only: returns a `ConvergenceProblem` |

Conventions: equation keys are short snake_case names, stable over time since tests and docs
refer to them; LaTeX uses a superscript `n` for the time level and a subscript `i` for the grid
index.

## How the docs read the cards

The API reference of the max-models sites is built by
[starlight-pydocs](https://ewels.github.io/starlight-pydocs/), which runs
[griffe](https://mkdocstrings.github.io/griffe/) as **static analysis**: nothing is imported.
Changing `__doc__` at class creation would never reach the pages. Instead:

- `methodcard.griffe_extension` finds the `@method(...)` calls and the class bodies that assign
  `equations`, reads the fields with `ast.literal_eval`, appends a **Numerics** section (Markdown
  with `$$` math, rendered by the site's KaTeX with its macros) to the docstring, and stores the
  card in `obj.extra["methodcard"]`;
- `methodcard export` runs the same extension and writes all cards as JSON, which the theme
  turns into the catalogue page.

So the fields must be **literals** in the source. Components may also be names of other methods;
they resolve to where those are defined. The generated test `test_docs_match` fails when the
static view and the runtime registry disagree, e.g. when `equations` is built from a variable.

## The checks

`method_suite("mypackage")` returns a test class that runs, for every card of the package:

| Test | Runs for | Checks |
| --- | --- | --- |
| `test_modules_import` | the package | every module imports; those that need a missing optional extra are skipped, with a message that names both |
| `test_card` | every card | a docstring summary; the components are registered |
| `test_docs_match` | every card | the card griffe reads equals the runtime one |
| `test_symbolic` | each `symbolic` rule | the implementation matches the SymPy rule on random inputs (via `lambdify`) |
| `test_convergence` | a convergence problem | the observed order is within the tolerance (0.1) of `order` |
| `test_conserves` | each key of `conserves` | the drift is round-off, falls with the declared order, or is there when declared `False` |
| `test_limits` | each key of `limits` | the problem stays bounded just below the limit and grows just above it (2 % by default) |
| `test_proofs` | each key of `proofs` | the catalogue has the proof as written, and its numerical check passes; skipped without a catalogue |
| `test_code_and_cards` | the package | warns about methods whose code changed since the last record while their card did not |

A key of `conserves` or `limits` without a problem in `checks` fails: a claim that nothing tests is
an assumption, and goes there.

A bare SymPy expression on a function is evaluated with the function itself, its symbols named
after the parameters. `Rule(expr, implementation=..., ranges=..., rtol=...)` covers classes and
other signatures. The convergence tests carry the `convergence` marker, which methodcard's
pytest plugin registers, so a slow suite can skip them (`-m "not convergence"`) and run them
nightly.

A `Rule` also takes:

- `atol` (default 0): the absolute tolerance. An identity that equals zero needs it, since a
  relative one accepts no round-off there.
- `fixed`: arguments held at one value, symbols of the rule (`{"degree": 3}`) or other arguments
  of the implementation (`{"geometry": "cylindrical"}`).
- `integers`: the names sampled as integers, both ends of their range included. A SymPy symbol
  declared with `integer=True` is one already.

`ranges` may name a symbol that cancels in the expression, such as a shift that must not change
the result: it is sampled and passed to the implementation all the same. A name that neither the
rule nor the implementation has is left out, so several rules can share one table of ranges.
Complex ends sample the rectangle between them, and complex results are compared with their
imaginary parts. The implementation may return an array of one value, also on a device (CuPy,
PyTorch): it is copied to the host.

A module whose import fails for want of an optional dependency (one of the package's extras) is
skipped. A module imported under another name than its distribution's is named in the call:
`method_suite("mypackage", optional=("cupy",))` for `cupy-cuda12x`. Every other import error
fails the suite.

## Conservation and stability

```python
@method(
    equations={"kick": r"..."},
    conserves={"energy": 2, "charge": "exact"},
    limits={"plasma_frequency": 2.0},
    checks={
        "energy": energy_problem,
        "charge": charge_problem,
        "plasma_frequency": stability_problem,
    },
)
```

- `ConservationProblem(drift, steps)`: `drift(step)` is the change of the quantity over a fixed
  time, divided by the scale that makes it comparable with one. The problem gives the scale: a
  momentum that starts at zero has none of its own.
- `StabilityProblem(growth)`: `growth(value)` is the factor by which a small perturbation grew
  when the criterion has that value.

## The evidence

`pytest --methodcard-update` writes what the tests showed into `methodcards.json` in the package
folder; commit it, and list it in the package data. Nobody writes it by hand. Each card has a
fingerprint of its code, one of the card, and the claims whose test passed:

| Claim | Evidence |
| --- | --- |
| `equations.<key>` | `rule`: the implementation matches the SymPy rule |
| `order` | `measured` |
| `conserves.<key>`, `limits.<key>` | `tested` |
| `proofs.<ID>` | `lean` or `lean in part` when Lean checks it, else `reviewed` or `not reviewed`, as the proof itself says |

An equation without evidence is text only. The card, the docs and `methodcard.evidence(name)` show
it. When the code or the card changes, its evidence is dropped until the tests are recorded again.
A partial run (`-k`) keeps the evidence of what it did not test, and a failed test removes it.

`methodcard changed mypackage --search src` lists the methods whose code changed while their card
did not, and returns 1 if there are any. Comments, formatting, docstrings and members with a card
of their own do not count as changes.

The catalogue of proofs is a folder with one folder per area, whose `README.md` ticks the written
proofs (`- [x] **[PU-04 · Title](folder/)**`). Each proof has a `README.md`, with
`Reviewed YYYY-MM-DD` once somebody has read it critically, and may have a `check.py` that fails
when the statement does not hold in numbers. `lean/coverage.csv` of the catalogue lists the proofs
in Lean: its `id` and its `label`, `full` when Lean checks every clause and `part` when it checks
some. Lean does not run in the tests of a card; the catalogue's own checks keep the table true. Name the catalogue in `METHODCARD_PROOFS` or in
`method_suite("mypackage", proofs=...)`.

## Lean, later

The `lean_theorems` field is kept, but not checked yet. Proofs will live in one shared Lean
project (Mathlib built once), with proofs namespaced by package, a SymPy-to-Lean generator for
simple update rules, and a check here that the named theorems exist. The chain would then be:
Lean proves properties of the real-number scheme, SymPy states the same scheme, and the
implementation is tested against SymPy. The Lean-to-SymPy link is generated, not proven.

## Limitations

- Lean proofs are about real-number math, not floating point or the Python code.
- Convergence tests confirm the order on the chosen problems, not in general; the same goes for
  the conserved quantities and the stability limits.
- The fingerprint covers the source of the method itself. A change in a compiled kernel or a helper
  that it calls is not seen.
- Not goals: proving the Python implementation correct, or generating code from SymPy or Lean.
