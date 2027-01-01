"""The pytest plugin of methodcard: the ``convergence`` marker and ``--methodcard-update``.

A module of its own, outside the package: pytest imports it at every start, also where no
card is tested, and before a coverage run has started.
"""

_RESULTS: dict = {}


def pytest_addoption(parser) -> None:
    """Add the option that records what the tests of the cards showed."""
    parser.getgroup("methodcard").addoption(
        "--methodcard-update",
        action="store_true",
        help="write what the tests of the method cards showed into methodcards.json",
    )


def pytest_configure(config) -> None:
    """Register the marker of the order-of-accuracy tests."""
    config.addinivalue_line(
        "markers",
        "convergence: an order-of-accuracy test of a method card (can be slow)",
    )
    _RESULTS.clear()


def pytest_runtest_logreport(report) -> None:
    """Collect the results; with xdist the workers' reports arrive here too."""
    if report.when != "call" or report.skipped:
        return
    for key, value in report.user_properties:
        if key == "methodcard":
            directory, name, claim, kind = value
            _RESULTS.setdefault(directory, []).append(
                (name, claim, kind, report.passed)
            )


def pytest_sessionfinish(session) -> None:
    """Write the records, in the main process only."""
    config = session.config
    if not config.getoption("--methodcard-update") or hasattr(config, "workerinput"):
        return
    from pathlib import Path

    from methodcard.evidence import update

    for directory, results in _RESULTS.items():
        update(Path(directory), results)
