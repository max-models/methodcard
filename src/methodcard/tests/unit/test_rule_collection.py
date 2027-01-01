"""Rules that cannot be built, and the module form of the export."""

import json
import subprocess
import sys

PACKAGE = """
from methodcard import method


def broken():
    raise ValueError("no such symbol")


def unknown():
    import no_such_dependency


def extra():
    import absent_extra


def fine():
    import sympy

    x = sympy.Symbol("x")
    return {"twice": 2 * x}


for name, rules in [("a", broken), ("b", unknown), ("c", extra), ("d", fine)]:

    def double(x):
        "Twice x."
        return 2 * x

    double.__qualname__ = name
    method(equations={"twice": "2x"}, symbolic=rules)(double)
"""


def test_rules_that_raise_fail_their_own_test(pytester):
    package = pytester.mkpydir("brokenrules")
    (package / "methods.py").write_text(PACKAGE)
    pytester.syspathinsert()
    pytester.makepyfile(
        test_cards="""
        from methodcard.testing import method_suite

        TestCards = method_suite("brokenrules", optional=["absent_extra"])
        """
    )
    result = pytester.runpytest_subprocess("-k", "test_symbolic", "-v", "-rs")
    result.stdout.fnmatch_lines_random(
        [
            "*test_symbolic?brokenrules.methods.a-rules? FAILED*",
            "*test_symbolic?brokenrules.methods.b-rules? FAILED*",
            "*test_symbolic?brokenrules.methods.c-rules? SKIPPED*",
            "*test_symbolic?brokenrules.methods.d-twice? PASSED*",
            "*ValueError: no such symbol*",
            "*No module named 'no_such_dependency'*",
            "*2 failed, 1 passed, 1 skipped*",
        ]
    )


def test_export_as_a_module(tmp_path):
    package = tmp_path / "src" / "one"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    done = subprocess.run(
        [sys.executable, "-m", "methodcard.export", "export", "one"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(done.stdout)["package"] == "one"
