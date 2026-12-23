"""The pytest plugin of methodcard: registers the ``convergence`` marker.

A module of its own, outside the package: pytest imports it at every start, also where no
card is tested, and before a coverage run has started.
"""


def pytest_configure(config) -> None:
    """Register the marker of the order-of-accuracy tests."""
    config.addinivalue_line(
        "markers",
        "convergence: an order-of-accuracy test of a method card (can be slow)",
    )
