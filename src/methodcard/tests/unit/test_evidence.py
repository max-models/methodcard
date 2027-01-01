"""The evidence behind a card, the changes of its code, and the checks of its claims."""

import json
import sys
import textwrap
from pathlib import Path

import griffe
import pytest

from methodcard import ConservationProblem, StabilityProblem, card, evidence, load
from methodcard.card import MethodCard
from methodcard.checks import check_conserved, check_limit
from methodcard.evidence import FILE, code_fingerprint, state, update
from methodcard.export import export, main
from methodcard.griffe_extension import MethodcardExtension
from methodcard.proofs import catalogue, find_catalogue, run_check
from methodcard.render import describe, markdown, page
from methodcard.search import search

DATA = Path(__file__).parents[1] / "data"
PACKAGE = '''
import sympy
from methodcard import ConservationProblem, NumericalMethod, StabilityProblem, method

x = sympy.Symbol("x")


@method(
    equations={"twice": "2x", "note": "y"},
    symbolic={"twice": 2 * x},
    conserves={"sign": "exact"},
    limits={"step": 2.0},
    proofs={"PU-04": "it is stable"},
    checks={
        "sign": lambda: ConservationProblem(lambda step: 0.0, steps=(1.0,)),
        "step": lambda: StabilityProblem(lambda step: 1.0 if step < 2 else 1e9),
    },
)
def twice(x):
    """Twice x."""
    return 2 * x  # a comment


class Scheme(NumericalMethod):
    """A scheme with a member that has its own card."""

    equations = {"update": "z"}

    def step(self):
        return 1

    @method(equations={"half": "x/2"})
    def half(self):
        """Half."""
        return 0.5
'''


@pytest.fixture
def package(tmp_path):
    folder = tmp_path / "evident"
    folder.mkdir()
    (folder / "__init__.py").write_text("")
    (folder / "methods.py").write_text(PACKAGE)
    return folder


def _change(package, old, new):
    source = package / "methods.py"
    text = source.read_text()
    assert text.count(old) == 1
    source.write_text(text.replace(old, new))


def _proofs(root, check="", reviewed=""):
    folder = root / "pushers" / "stability"
    folder.mkdir(parents=True)
    (folder / "README.md").write_text(f"# PU-04\n\nWritten 2026-12-23. {reviewed}\n")
    (folder / "check.py").write_text(check)
    (root / "pushers" / "README.md").write_text(
        "- [x] **[PU-04 · Stability limit](stability/)** · known · 1 — stable.\n"
        "- [ ] **PU-07 · Open** · open · 3 — not proved.\n"
    )
    return root


NAME = "evident.methods.twice"


def test_only_the_code_itself_counts(package):
    def prints():
        names = ("twice", "Scheme", "Scheme.half")
        return [code_fingerprint(package, f"evident.methods.{name}") for name in names]

    first = prints()
    assert None not in first and len(set(first)) == 3
    _change(package, "2 * x  # a comment", "(2 *\n        x)")
    _change(package, '"""Twice x."""', '"""Two times x."""')
    _change(package, '"note": "y"', '"note": "z"')
    _change(package, '{"update": "z"}', '{"update": "w"}')
    assert prints() == first
    _change(package, "return 0.5", "return 0.25")
    assert prints()[:2] == first[:2] and prints()[2] != first[2]
    _change(package, "return 1\n", "return 3\n")
    assert prints()[1] != first[1]
    assert code_fingerprint(package, "evident.methods.nothing") is None
    assert code_fingerprint(package, "evident.nothing.twice") is None
    assert code_fingerprint(package, "evident.methods") is None


def test_the_fingerprint_is_the_same_on_every_python(package):
    # the value itself: ast.dump differs between versions, the fingerprint must not
    assert code_fingerprint(package, NAME) == "8e66a0cffacc"


def test_a_definition_under_a_condition_is_found(package):
    (package / "methods.py").write_text(
        "if True:\n    def twice(x):\n        return x\nelse:\n    twice = None\n"
        "try:\n    pass\nexcept ImportError:\n    def other(x):\n        return x\n"
    )
    assert code_fingerprint(package, NAME) is not None
    assert code_fingerprint(package, "evident.methods.other") is not None


def test_the_records_follow_the_code_and_the_card(package):
    results = [
        (NAME, "", "", True),
        (NAME, "equations.twice", "rule", True),
        (NAME, "limits.step", "tested", False),
    ]
    update(package, results)
    text = (package / FILE).read_text()
    card = {c["name"]: c for c in export("evident", [package.parent])["cards"]}[NAME]
    assert card["evidence"] == {"equations.twice": "rule"} and not card["changed"]
    # the API reference shows it in the docstring
    root = griffe.load(
        "evident",
        search_paths=[str(package.parent)],
        extensions=griffe.load_extensions(MethodcardExtension()),
    )
    assert "*twice* (checked by a SymPy rule)" in root["methods.twice"].docstring.value
    # another run of one test keeps the rest, a failure takes its claim away
    update(package, [(NAME, "conserves.sign", "tested", True)])
    assert len(json.loads((package / FILE).read_text())[NAME]["evidence"]) == 2
    update(package, [(NAME, "conserves.sign", "tested", False)])
    assert (package / FILE).read_text() == text
    # the code changes: nothing is backed, and the card is told
    _change(package, "return 2 * x", "return x + x")
    card = {c["name"]: c for c in export("evident", [package.parent])["cards"]}[NAME]
    assert card["evidence"] == {} and card["changed"]
    # the card changes too: somebody has looked at it
    _change(package, '"note": "y"', '"note": "z"')
    card = {c["name"]: c for c in export("evident", [package.parent])["cards"]}[NAME]
    assert card["evidence"] == {} and not card["changed"]
    # a method that is gone leaves the file with the next run
    _change(package, "def twice", "def thrice")
    update(package, [])
    assert json.loads((package / FILE).read_text()) == {}


def test_no_record_says_nothing():
    assert state(None, "a", "b") == ({}, False)
    assert state({"code": "a", "card": "b", "evidence": {}}, None, "b") == ({}, False)


def test_the_command_lists_the_changes(package, capsys):
    arguments = ["changed", "evident", "--search", str(package.parent)]
    update(package, [(NAME, "", "", True)])
    assert main(arguments) == 0
    _change(package, "return 2 * x", "return x + x")
    assert main(arguments) == 1
    assert "evident.methods.twice  evident/methods.py:" in capsys.readouterr().out


@pytest.mark.parametrize("workers", [(), ("-n", "2")])
def test_the_suite_writes_what_it_showed(pytester, workers):
    package = pytester.mkpydir("evident")
    (package / "methods.py").write_text(PACKAGE)
    root = _proofs(pytester.path / "proofs")
    pytester.syspathinsert()
    pytester.makepyfile(
        test_cards=f"""
        from methodcard.testing import method_suite

        TestCards = method_suite("evident", proofs={str(root)!r})
        """
    )
    pytester.runpytest_subprocess("--methodcard-update", *workers).assert_outcomes(
        passed=13, skipped=2
    )
    records = json.loads((package / FILE).read_text())
    assert set(records) == {
        NAME,
        "evident.methods.Scheme",
        "evident.methods.Scheme.half",
    }
    assert records[NAME]["evidence"] == {
        "conserves.sign": "tested",
        "equations.twice": "rule",
        "limits.step": "tested",
        "proofs.PU-04": "not reviewed",
    }
    before = (package / FILE).read_text()
    pytester.runpytest_subprocess("--methodcard-update", "-k", "test_limits")
    assert (package / FILE).read_text() == before
    _change(package, "return 2 * x", "return x + x")
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=14, skipped=1, warnings=1)
    result.stdout.fnmatch_lines(["*code changed since the card was checked*twice*"])
    assert (package / FILE).read_text() == before


def test_the_suite_refuses_claims_that_nothing_tests(pytester, monkeypatch):
    package = pytester.mkpydir("claims")
    (package / "methods.py").write_text(
        textwrap.dedent(
            '''
            from methodcard import method

            @method(equations={"a": "b"}, conserves={"energy": "exact"})
            def untested():
                """No check."""

            @method(equations={"a": "b"}, checks={"energy": lambda: None})
            def undeclared():
                """A check of nothing."""

            @method(equations={"a": "b"}, proofs={"PU-07": "x", "PU-04": "y"})
            def unproved():
                """One proof is not written, the check of the other fails."""
            '''
        )
    )
    root = _proofs(pytester.path / "proofs", check="raise SystemExit('wrong sign')")
    pytester.syspathinsert()
    pytester.makepyfile(
        test_cards="""
        from methodcard.testing import method_suite

        TestCards = method_suite("claims")
        """
    )
    result = pytester.runpytest_subprocess("-rs")
    result.stdout.fnmatch_lines(["*no catalogue of proofs*"])
    monkeypatch.setenv("METHODCARD_PROOFS", str(root))
    result = pytester.runpytest_subprocess()
    result.stdout.fnmatch_lines_random(
        [
            "*energy is declared, but checks has no 'energy'*",
            "*checks of undeclared keys: ?'energy'?*",
            "*no proof PU-07 is written*",
            "*the check of PU-04 fails*",
            "*wrong sign*",
        ]
    )
    result.assert_outcomes(passed=9, failed=4, skipped=2)


def test_the_catalogue(tmp_path, monkeypatch):
    root = _proofs(tmp_path / "proofs", reviewed="Reviewed 2026-12-31.")
    assert list(catalogue(root)) == ["PU-04"]
    assert catalogue(root)["PU-04"].kind == "reviewed"
    assert run_check(catalogue(root)["PU-04"].folder) == ""
    monkeypatch.delenv("METHODCARD_PROOFS", raising=False)
    assert find_catalogue() is None and find_catalogue(root / "no") is None
    monkeypatch.setenv("METHODCARD_PROOFS", str(root))
    assert find_catalogue() == root


@pytest.mark.parametrize(
    ("label", "kind"),
    [("full", "lean"), ("part", "lean in part"), ("not yet", "not reviewed")],
)
def test_a_proof_in_lean(tmp_path, label, kind):
    root = _proofs(tmp_path / "proofs")
    (root / "lean").mkdir()
    (root / "lean" / "coverage.csv").write_text(
        f'id,label,module,not_covered\nSH-01,full,A,\nPU-04,{label},B,"a, b"\n'
    )
    assert catalogue(root)["PU-04"].kind == kind


def test_conservation_claims():
    def problem(drift):
        return ConservationProblem(drift, steps=(0.1, 0.05))

    check_conserved(problem(lambda h: 1e-15), "exact")
    check_conserved(problem(lambda h: -(h**2)), 2)
    check_conserved(problem(lambda h: h), False)
    for drift, claim in (
        (lambda h: h, "exact"),
        (lambda h: h, 2),
        (lambda h: 0, False),
    ):
        with pytest.raises(AssertionError, match="declared"):
            check_conserved(problem(drift), claim)


def test_a_limit_is_tested_from_both_sides():
    problem = StabilityProblem(lambda value: 1.0 if value < 2 else float("nan"))
    check_limit(problem, 2.0)
    with pytest.raises(AssertionError, match="unstable below"):
        check_limit(problem, 2.5)
    with pytest.raises(AssertionError, match="stable above"):
        check_limit(problem, 1.5)


@pytest.mark.parametrize(
    "field",
    [
        {"conserves": "energy"},
        {"conserves": {"energy": True}},
        {"conserves": {"energy": "nearly"}},
        {"conserves": {"energy": 0}},
        {"limits": 2},
        {"limits": {"step": 0}},
        {"limits": {"step": True}},
        {"limits": {"step": "2"}},
        {"limits": {"step": float("inf")}},
        {"proofs": ("PU-04",)},
        {"proofs": {"4": "stable"}},
        {"proofs": {"PU-04": ""}},
    ],
)
def test_wrong_claims_are_refused(field):
    with pytest.raises(TypeError):
        MethodCard.build("a.b", equations={"x": "y"}, **field)


def test_the_conserved_quantities_are_searched():
    load("toymethods")
    cards = export("toymethods", [DATA])["cards"]
    assert search(cards, "conserves energy")[0]["name"].endswith("Leapfrog")


def test_the_claims_are_shown_with_their_evidence():
    load("toymethods")
    assert evidence("toymethods.schemes.Leapfrog") == {}
    with pytest.raises(LookupError):
        evidence("toymethods.schemes.Nothing")
    card = MethodCard.build(
        "a.b.c",
        equations={"x": "y", "z": "w"},
        order=2,
        conserves={"speed": "exact", "energy": 2, "momentum": False},
        limits={"plasma_frequency": 2},
        proofs={"PU-04": "stable"},
    )
    backed = {
        "equations.x": "rule",
        "order": "measured",
        "conserves.speed": "tested",
        "proofs.PU-04": "not reviewed",
    }
    text = describe(card, backed)
    for part in (
        "y (checked by a SymPy rule)",
        "z  w\n",
        "order: 2 (measured)",
        "speed: exact (tested); energy: drift of order 2; momentum: not conserved",
        "stable up to: plasma frequency: 2",
        "PU-04: stable (proof, not reviewed)",
    ):
        assert part in text
    text = markdown(card, evidence=backed)
    for part in (
        "*x* (checked by a SymPy rule)\n\n$$\ny\n$$",
        "Order of accuracy: 2 (measured).",
        "Conserves:\n\n- speed: exact (tested)\n- energy: drift of order 2\n",
    ):
        assert part in text
    shown = page(
        {
            "package": "a",
            "cards": [{**card.to_dict(), "module": "a.b", "evidence": backed}],
        }
    )
    assert "*x* (checked by a SymPy rule)\n\n```math\ny\n```\n\n*z*\n" in shown
    assert "- Conserves: speed: exact (tested)\n- Conserves: energy" in shown
    assert "- Order of accuracy: 2 (measured)" in shown


def test_the_records_of_an_imported_package(package, monkeypatch):
    monkeypatch.syspath_prepend(str(package.parent))
    update(package, [(NAME, "equations.twice", "rule", True)])
    load("evident")
    assert evidence(NAME) == {"equations.twice": "rule"}
    shown = card(sys.modules["evident.methods"].twice)._repr_markdown_()
    assert "*twice* (checked by a SymPy rule)" in shown
    assert evidence("evident.methods.Scheme") == {}
