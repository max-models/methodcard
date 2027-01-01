# Changelog

All notable changes to this project are documented in this file and maintained manually. The
format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [0.2.0] - 2027-01-01

### Added

- `pytest --methodcard-update` records what backs each claim of a card (a SymPy rule, a measured
  order, a test, a proof) in `methodcards.json`; the card (also in Jupyter), the catalogue and the API pages of the docs, the export and
  `methodcard.evidence` show it.
- `conserves` and `limits`: conserved quantities and stability limits, tested with a
  `ConservationProblem` or `StabilityProblem` from `checks`.
- `proofs`: the written proofs of a method by ID, looked up in a catalogue (`METHODCARD_PROOFS`), with
  those that Lean checks named as such.
- `methodcard changed <package>` and a warning of `method_suite` name the methods whose code changed
  while their card did not.
- `methodcard search <words>` and `methodcard show <name>` find methods in the cards of every checkout
  below a folder (`--root`), without importing them.
- `methodcard export --format markdown`: the cards of a package as one page for GitHub.
- `supports`: what a method takes (dimensions, a magnetic field, several ranks, ...) as literals by key,
  in the card, the docs and the export.
- Vector rules: a SymPy `Matrix` or a tuple of expressions is compared component by component.
- `ConvergenceProblem` takes `norm`, which reduces the pointwise errors of `error`.
- A rule function that raises fails its own test (`<card>-rules`), not the collection; rules whose
  import fails are no longer left out without a word.
- `python -m methodcard.export` runs the export.
- `Rule` takes `atol`, `fixed` (arguments held at one value) and `integers`; a SymPy symbol with
  `integer=True` is sampled as an integer.
- `check_rule` samples every name in `ranges`, also a symbol that cancels in the expression,
  and passes it to an implementation that takes it. It takes complex ranges and results, and
  arrays of one value on a device (CuPy, PyTorch).
- The `convergence` marker is registered by methodcard's pytest plugin: packages need no entry
  in their pytest configuration.
- `method_suite` skips the modules that need a missing optional extra, with a message that names
  them; `optional=` names modules whose distribution has another name (`cupy`).

## [0.1.0] - 2026-11-02

### Added

- `MethodCard`: the math of a numerical method (equations, order, assumptions, references,
  Lean theorems, components), validated on construction.
- `NumericalMethod` mixin and `@method(...)` decorator, which register the cards per package
  (`registry`, `entries`, `card`, `load`); cards render in Jupyter (`_repr_markdown_`,
  `_repr_latex_`) and as text (`describe`).
- `methodcard.griffe_extension`: reads the cards statically and adds a "Numerics" section to the
  docstrings, for starlight-pydocs; `methodcard export` writes them as JSON.
- `methodcard.testing.method_suite`: generated tests for a package's cards (SymPy rules,
  orders of convergence, docs against runtime); `Rule`, `ConvergenceProblem`, `observed_order`.
- Docs: the "Method cards" notebook and the design page.
- The griffe extension leaves the attributes that declare a card (`equations`, `order`, ...)
  out of the API reference; the "Numerics" section shows them.
- Cards on properties (`@property` over `@method(...)`), which griffe sees as attributes.
- SymPy rules with special functions (`erf`, ...): the rules are evaluated with mpmath, point by point.

### Removed

- The template's `main` entry point and example script.
