"""Research Atlas • Account A."""

from pathlib import Path

# Import the operation modules once to register their public handlers.
from . import backup, documents, evidence, exports, records, search  # noqa: F401
from .api import Core

__all__ = ["open_core"]


def open_core(data_dir: Path) -> Core:
    """Open or migrate a local library and reconcile interrupted imports."""
    return Core(data_dir)
