import os
import sys


def asset(name: str) -> str:
    """Caminho de um arquivo em assets/ (funciona tambem empacotado com PyInstaller)."""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", name)
