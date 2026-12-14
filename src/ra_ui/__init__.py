"""RA/1.0. QApplication and services belong to the host."""

from PySide6.QtWidgets import QMainWindow


def create_window(*, core_call, engine_run, parent=None) -> QMainWindow:
    from .window import Workbench

    return Workbench(core_call, engine_run, parent)
