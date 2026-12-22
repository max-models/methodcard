"""The suite of a package whose optional dependencies are not all installed."""

import pytest

from methodcard import testing

CARD = """
from methodcard import method


@method(equations={{"update": "x = {name}"}}, components=({components}))
def {name}(x):
    \"\"\"A method.\"\"\"
    return x
"""


@pytest.fixture
def package(pytester, monkeypatch):
    """A package with a module that needs the missing module named in the call."""

    def build(name: str, imports: str, requires: list[str], **options):
        root = pytester.mkpydir(name)
        (root / "core.py").write_text(
            CARD.format(name="core", components=f"'{name}.solver.fast',")
        )
        (root / "solver.py").write_text(
            imports + CARD.format(name="fast", components="")
        )
        monkeypatch.setattr(
            testing.metadata, "packages_distributions", lambda: {name: [f"{name}-dist"]}
        )
        monkeypatch.setattr(testing.metadata, "requires", lambda dist: requires)
        pytester.syspathinsert()
        pytester.makepyfile(
            "from methodcard.testing import method_suite\n"
            f"TestCards = method_suite({name!r}, **{options!r})"
        )
        return pytester.runpytest("-rs")

    return build


REQUIRES = ["numpy", 'absent-solver>=2; extra == "fast"', "absent_core<3"]


def test_a_module_that_needs_a_missing_extra_is_skipped(package):
    result = package("toyextra", "import absent_solver.krylov\n", REQUIRES)
    result.assert_outcomes(passed=4, skipped=3)  # two empty parameter sets
    result.stdout.fnmatch_lines(
        ["*modules not checked: toyextra.solver needs absent_solver (extra fast)*"]
    )


def test_an_import_error_with_a_hint_is_followed_to_its_cause(package):
    imports = (
        "try:\n    import absent_solver\n"
        "except ImportError as error:\n"
        "    raise ImportError('install toyhint[fast]') from error\n"
    )
    result = package("toyhint", imports, REQUIRES)
    result.assert_outcomes(passed=4, skipped=3)


def test_a_module_named_optional_is_skipped(package):
    result = package("toynamed", "import absent_gpu\n", [], optional=("absent_gpu",))
    result.assert_outcomes(passed=4, skipped=3)
    result.stdout.fnmatch_lines(["*toynamed.solver needs absent_gpu (optional)*"])


@pytest.mark.parametrize(
    ("name", "imports"),
    [
        ("toytypo", "import absent_slover\n"),  # in no extra
        ("toyrequired", "import absent_core\n"),  # a required dependency
        ("toyown", "import toyown.absent_solver\n"),  # a module of its own
        ("toysub", "import numpy.absent_solver\n"),  # of an installed package
        ("toyraise", "raise ImportError('absent_solver')\n"),
        ("toybug", "1 / 0\n"),
    ],
)
def test_other_failures_are_not_skipped(package, name, imports):
    result = package(name, imports, REQUIRES)
    outcomes = result.parseoutcomes()
    assert outcomes["failed"] >= 1
    result.stdout.fnmatch_lines([f"*modules that failed to import*{name}.solver*"])


def test_optional_is_a_collection():
    with pytest.raises(TypeError, match="collection"):
        testing.method_suite("toymethods", optional="cupy")


def test_the_convergence_marker_is_registered(pytester):
    pytester.makepyfile(
        "import pytest\n@pytest.mark.convergence\ndef test_order(): pass"
    )
    result = pytester.runpytest_subprocess("--strict-markers", "-m", "convergence")
    result.assert_outcomes(passed=1)
    # the plugin does not import the package
    pytester.makepyfile(
        "import sys\ndef test_lean(): assert 'methodcard' not in sys.modules"
    )
    pytester.runpytest_subprocess().assert_outcomes(passed=1)
