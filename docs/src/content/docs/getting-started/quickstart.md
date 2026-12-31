---
title: Quickstart
description: Add method cards to a package, with their tests and docs.
---

First, ensure that `methodcard` is [installed](/methodcard/getting-started/installation/)
(`methodcard[symbolic]` for the SymPy checks).

## Declare the math

On a class, with the mixin next to its functional base:

```python
from methodcard import NumericalMethod


class Drift(Propagator, NumericalMethod):
    """Advance positions at fixed velocity."""

    equations = {"update": r"x^{n+1} = x^n + v^n \Delta t"}
    assumptions = ("velocity constant over the step",)
```

On a function, with the decorator:

```python
from methodcard import method


@method(
    equations={"attenuation": r"\frac{dN}{ds} = -n_e \sigma_s N"},
    order=2,
    references=("Suzuki et al., PPCF 40, 2097 (1998)",),
)
def deposit(beam, plasma, ds):
    """Attenuate the beam markers along their paths."""
```

Write the metadata as literals: the docs read it from the source, without importing the code.
See [Design](/methodcard/development/design/) for every field.

## Test it

One test module in the package:

```python
from methodcard.testing import method_suite

TestMethodCards = method_suite("mypackage")
```

A rule may be a vector, a SymPy `Matrix` or a tuple of expressions, for an implementation that
returns an array of that shape.

A `ConvergenceProblem` whose `error` returns the error at every point takes
`norm=`, for example `lambda e: np.sqrt(np.mean(e**2))`.

The tests of the orders of convergence carry the `convergence` marker, which methodcard registers
with pytest: `pytest -m "not convergence"` leaves them out.

Then record what the tests showed, and commit the file it writes, `src/mypackage/methodcards.json`:

```bash
uv run pytest tests/test_method_cards.py --methodcard-update
```

The cards then say what backs each claim. When the code of a method changes later and its card does
not, the tests warn.

## Document it

In `docs/astro.config.mjs` of a site on the shared
[maxpages](https://github.com/max-models/maxpages):

```js
export default defineDocs({ /* ... */ methodcard: true });
```

Each method's API page then has a "Numerics" section, and `/numerics/` lists all cards. The
same data, as JSON:

```bash
methodcard export mypackage --search src -o cards.json
```

## Profiling

`methodcard.export` is a [scope-profiler](https://github.com/max-models/scope-profiler)
region with the opt-in tag `methodcard`, off unless enabled, e.g. with
`SCOPE_PROFILER_ENABLE_TAGS=methodcard`.
