"""TextIngester - drag in photos of handwriting, get a Word document.

Runs fully locally against Ollama, and learns your handwriting from samples and from the
corrections you make before saving.

    core/   model calls, learning data, Word export (no GUI)
    ui/     the Tkinter window; restyle it in ui/theme.py
"""

import os

from core.store import Store
from ui.main_window import MainWindow

APP_DIR = os.path.dirname(os.path.abspath(__file__))


def main():
    MainWindow(Store(APP_DIR)).run()


if __name__ == "__main__":
    main()
