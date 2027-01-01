"""The search over the cards of several checkouts, and the Markdown page."""

import pytest

from methodcard.export import export, main
from methodcard.render import page
from methodcard.search import collect, packages, search, words
from methodcard.tests.conftest import DATA

SOLVERS = '''
from methodcard import method


@method(equations={"cut_cell": "a"}, assumptions=("a uniform grid",))
def solve_poisson():
    """Solve the Poisson equation with cut cells."""


@method(equations={"update": "b"}, assumptions=("the Poisson field is given; no cut cells",))
def boris_push():
    """Push markers."""
'''
SMOOTH = '''
from methodcard import method


@method(equations={"filter": "c"})
def smooth():
    """Smooth the Poisson source."""
'''


@pytest.fixture
def checkouts(tmp_path):
    """Two checkouts with cards, one without, and folders that are not checkouts."""

    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    write(tmp_path / "one/src/one/__init__.py", "")
    write(tmp_path / "one/src/one/solvers.py", SOLVERS)
    write(tmp_path / "two/src/two/__init__.py", SMOOTH)
    write(tmp_path / "plain/src/plain/__init__.py", "X = 1\n")
    write(tmp_path / "worktrees/copy/src/one/__init__.py", SMOOTH)
    write(tmp_path / ".venv/src/hidden/__init__.py", SMOOTH)
    write(tmp_path / "notes/readme.md", "methodcard")
    return tmp_path


def test_packages_are_the_checkouts_with_cards(checkouts):
    assert [name for name, _ in packages(checkouts)] == ["one", "two"]
    assert [name for name, _ in packages(checkouts / "one")] == ["one"]


def test_a_package_cloned_twice_is_read_once(checkouts):
    for folder in ("a-copy", "two-old"):
        copy = checkouts / folder / "src/two/__init__.py"
        copy.parent.mkdir(parents=True)
        copy.write_text(SMOOTH)
    assert dict(packages(checkouts))["two"] == checkouts / "two/src"


def test_words_split_names():
    assert words("BorisPusher.push_markers 2d") == [
        "boris",
        "pusher",
        "push",
        "markers",
        "2d",
    ]
    assert words("DSMCCollisions") == ["dsmc", "collisions"]


def test_search_ranks_by_words_then_by_where(checkouts):
    cards = collect(checkouts)
    names = [card["name"] for card in search(cards, "poisson cut cell")]
    assert names == ["one.solvers.solve_poisson", "one.solvers.boris_push"]
    assert [c["name"] for c in search(cards, "Poisson")] == [
        "one.solvers.solve_poisson",
        "two.smooth",
        "one.solvers.boris_push",
    ]
    assert search(cards, "tokamak") == [] and search(cards, "?") == []


def test_command_line(checkouts, capsys):
    root = ["--root", str(checkouts)]
    assert main(["search", "poisson", "-n", "1", *root]) == 0
    out = capsys.readouterr().out
    assert out.startswith("one.solvers.solve_poisson\n    Solve the Poisson")
    assert "(2 more: -n 3)" in out
    assert main(["search", "tokamak", *root]) == 1
    assert "no method matches 'tokamak'" in capsys.readouterr().err
    assert main(["show", "solve_poisson", *root]) == 0
    out = capsys.readouterr().out
    assert "cut_cell  a" in out and "in: one/solvers.py:5" in out
    assert main(["show", "olve_poisson", *root]) == 1
    assert "no method" in capsys.readouterr().err


def test_a_broken_checkout_is_left_out(checkouts, monkeypatch, capsys):
    import methodcard.search as module

    def broken(package, source):
        if package == "one":
            raise ValueError("cannot be read")
        return export(package, source)

    monkeypatch.setattr(module, "export", broken)
    monkeypatch.setattr(module, "packages", lambda root: [("one", checkouts)])
    assert collect(checkouts) == []
    assert "one left out: ValueError: cannot be read" in capsys.readouterr().err


def test_markdown_page(tmp_path):
    data = export("toymethods", [DATA])
    text = page(data)
    assert text.startswith("# toymethods: the equations\n\n## toymethods.schemes\n")
    assert "### Particle.energy\n" in text
    assert "```math\nx^{n+1} = x^n + v^n \\Delta t\n```" in text
    assert "- Order of accuracy: x: 2, v: 2\n- Supports dimensions: 1D, 2D\n" in text
    assert "- Built from `toymethods.schemes.Kick`" in text
    data["cards"][0]["assumptions"] = ["$a$, not `$b$`"]
    assert "- Assumes: $`a`$, not `$b$`" in page(data)
    out = tmp_path / "equations.md"
    command = ["export", "toymethods", "--search", str(DATA), "--format", "markdown"]
    assert main([*command, "-o", str(out)]) == 0
    assert out.read_text() == text
