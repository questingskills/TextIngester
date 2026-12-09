"""The main window: tabs, Ollama status bar, and the background-task plumbing the tabs share."""

import queue
import threading
from tkinter import ttk, messagebox

from tkinterdnd2 import TkinterDnD

from core import engine
from . import theme
from .training_tab import TrainingTab
from .transcribe_tab import TranscribeTab
from .widgets import HatchRule


class MainWindow:
    def __init__(self, store):
        self.store = store
        self.root = TkinterDnD.Tk()
        self.root.title("TextIngester")
        self.root.geometry("1380x880")
        self.root.minsize(1050, 640)
        theme.apply(self.root)
        self._events = queue.Queue()

        self._build_header()

        bar = ttk.Frame(self.root, padding=(16, 4, 16, 8))
        bar.pack(side="bottom", fill="x")
        self.ollama_status = ttk.Label(bar, text="Checking Ollama…", style="Small.TLabel", cursor="hand2")
        self.ollama_status.pack(side="left")
        self.ollama_status.bind("<Button-1>", lambda e: self.check_ollama())
        ttk.Label(bar, text=f"learning data · {store.dir}", style="Small.TLabel").pack(side="right")
        ttk.Separator(self.root).pack(side="bottom", fill="x", padx=16)

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=10, pady=(4, 6))
        self.transcribe_tab = TranscribeTab(nb, self)
        self.training_tab = TrainingTab(nb, self)
        nb.add(self.transcribe_tab, text="Transcribe")
        nb.add(self.training_tab, text="Train my handwriting")

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._poll_events)
        self.check_ollama()

    def _build_header(self):
        header = ttk.Frame(self.root, padding=(18, 12, 18, 0))
        header.pack(fill="x")
        ttk.Label(header, image=theme.ink_image("capital.png", height=64)).pack(side="left", padx=(0, 14))
        words = ttk.Frame(header)
        words.pack(side="left", anchor="s", pady=(0, 6))
        ttk.Label(words, text="TextIngester", style="Title.TLabel").pack(anchor="w")
        ttk.Label(words, text="from pen to page · read on your own machine, learned from your own hand",
                  style="Tagline.TLabel").pack(anchor="w")
        HatchRule(self.root).pack(fill="x", padx=18, pady=(8, 4))

    # ---------- background work ----------
    def call_soon(self, fn, *args):
        """Thread-safe: run fn(*args) on the Tk thread."""
        self._events.put((fn, args))

    def run_bg(self, fn, on_done, on_error):
        """Run fn() on a worker thread; then on_done(result) or on_error(exc) on the Tk thread."""
        def worker():
            try:
                result = fn()
            except Exception as e:  # noqa: BLE001 - reported to the UI
                self.call_soon(on_error, e)
            else:
                self.call_soon(on_done, result)
        threading.Thread(target=worker, daemon=True).start()

    def _poll_events(self):
        try:
            while True:
                fn, args = self._events.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_events)

    # ---------- cross-tab ----------
    def learning_changed(self):
        """Samples, fixes or the style note changed: refresh the Train tab."""
        self.training_tab.refresh()

    def check_ollama(self):
        self.ollama_status.configure(text="Checking Ollama…", style="Small.TLabel")

        def show(result):
            ok, msg = result
            self.ollama_status.configure(
                text=("● " if ok else "✖ ") + msg + ("" if ok else "  (click to recheck)"),
                style="Small.TLabel" if ok else "Error.TLabel")
        self.run_bg(engine.check_ollama, show, lambda e: show((False, str(e))))

    # ---------- lifecycle ----------
    def _on_close(self):
        if self.transcribe_tab.has_unsaved() and not messagebox.askyesno(
                "Quit", "Some transcribed pages aren't saved to a Word document yet. Quit anyway?"):
            return
        self.root.destroy()

    def run(self):
        self.root.mainloop()
