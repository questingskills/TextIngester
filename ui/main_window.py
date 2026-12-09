"""The main window: tabs, Ollama status bar, and the background-task plumbing the tabs share."""

import queue
import threading
from tkinter import ttk, messagebox

from tkinterdnd2 import TkinterDnD

from core import engine
from . import theme
from .training_tab import TrainingTab
from .transcribe_tab import TranscribeTab


class MainWindow:
    def __init__(self, store):
        self.store = store
        self.root = TkinterDnD.Tk()
        self.root.title("TextIngester - handwriting to Word")
        self.root.geometry("1350x820")
        self.root.minsize(1000, 600)
        theme.apply(self.root)
        self._events = queue.Queue()

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=6, pady=(6, 0))
        self.transcribe_tab = TranscribeTab(nb, self)
        self.training_tab = TrainingTab(nb, self)
        nb.add(self.transcribe_tab, text="  Transcribe  ")
        nb.add(self.training_tab, text="  Train my handwriting  ")

        bar = ttk.Frame(self.root)
        bar.pack(fill="x", padx=8, pady=4)
        self.ollama_status = ttk.Label(bar, text="Checking Ollama…", style="Muted.TLabel", cursor="hand2")
        self.ollama_status.pack(side="left")
        self.ollama_status.bind("<Button-1>", lambda e: self.check_ollama())
        ttk.Label(bar, text=f"samples & learning data: {store.dir}", style="Muted.TLabel").pack(side="right")

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._poll_events)
        self.check_ollama()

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
        self.ollama_status.configure(text="Checking Ollama…", style="Muted.TLabel")

        def show(result):
            ok, msg = result
            self.ollama_status.configure(
                text=("● " if ok else "✖ ") + msg + ("" if ok else "  (click to recheck)"),
                style="Ok.TLabel" if ok else "Error.TLabel")
        self.run_bg(engine.check_ollama, show, lambda e: show((False, str(e))))

    # ---------- lifecycle ----------
    def _on_close(self):
        if self.transcribe_tab.has_unsaved() and not messagebox.askyesno(
                "Quit", "Some transcribed pages aren't saved to a Word document yet. Quit anyway?"):
            return
        self.root.destroy()

    def run(self):
        self.root.mainloop()
