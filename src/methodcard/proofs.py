"""The catalogue of proofs that cards name by ID (``proofs = {"PU-04": "..."}``).

A folder with one folder per area; the README of an area lists its statements, and a ticked
entry links to the folder of its proof::

    - [x] **[PU-04 · Stability limit](stability_limit/)** · known · 1 — ...

The proof has a README and a ``check.py`` that exits non-zero when its numerical check fails.
A proof somebody has read critically says ``Reviewed 2026-12-31`` in its README.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path

#: The environment variable with the folder of the catalogue.
VARIABLE = "METHODCARD_PROOFS"

_TICKED = re.compile(r"^- \[x\] \*\*\[([A-Z]{2}-\d+) · (.+?)\]\((\w+)/\)\*\*", re.M)
_REVIEWED = re.compile(r"\bReviewed \d{4}-\d\d-\d\d")


@dataclass(frozen=True)
class Proof:
    """A proof that is written.

    Attributes:
        title: Its title in the catalogue.
        folder: Its folder.
        reviewed: Whether somebody has read it critically.
    """

    title: str
    folder: Path
    reviewed: bool


def catalogue(root: Path) -> dict[str, Proof]:
    """The proofs that are written, by ID."""
    proofs = {}
    for area in sorted(root.glob("*/README.md")):
        for key, title, slug in _TICKED.findall(area.read_text(encoding="utf-8")):
            folder = area.parent / slug
            readme = folder / "README.md"
            text = readme.read_text(encoding="utf-8") if readme.is_file() else ""
            proofs[key] = Proof(title, folder, bool(_REVIEWED.search(text)))
    return proofs


def find_catalogue(root: str | Path | None = None) -> Path | None:
    """The folder given, else that of ``METHODCARD_PROOFS``; ``None`` if it is not there."""
    chosen = root or os.environ.get(VARIABLE)
    return Path(chosen) if chosen and Path(chosen).is_dir() else None


@cache
def run_check(folder: Path) -> str:
    """Run the numerical check of a proof, once per session.

    Returns:
        What it printed if it failed, else an empty string.
    """
    done = subprocess.run(
        [sys.executable, str(folder / "check.py")],
        capture_output=True,
        text=True,
        timeout=300,
    )
    return (done.stdout + done.stderr or "failed") if done.returncode else ""
