"""TextIngester - drag in photos of handwriting, get a Word document.

Runs fully locally against Ollama. Learns your handwriting from samples and from
the corrections you make before saving.
"""

import datetime
import difflib
import math
import os
import time
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from PIL import Image, ImageOps, ImageTk
from tkinterdnd2 import TkinterDnD, DND_FILES

import docx_out
import engine
from store import Store

APP_DIR = os.path.dirname(os.path.abspath(__file__))
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def is_image(path):
    return os.path.isfile(path) and os.path.splitext(path)[1].lower() in IMAGE_EXTS


def load_preview(path, max_w, max_h):
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((max(50, max_w), max(50, max_h)), Image.LANCZOS)
    return ImageTk.PhotoImage(img)


class Page:
    def __init__(self, path):
        self.path = path
        self.model_text = ""   # what the model produced
        self.text = ""         # current (possibly edited) text
        self.error = None
        self.learned_text = None   # text last fed into learning (avoid double-learning)
        self.sample_id = None      # sample created from this page's correction


class ImagePreview(ttk.Label):
    """A label that shows an image scaled to fit, re-rendering on resize."""

    def __init__(self, master, **kw):
        super().__init__(master, anchor="center", **kw)
        self._path = None
        self._photo = None
        self._after = None
        self.bind("<Configure>", lambda e: self._schedule())

    def show(self, path):
        self._path = path
        self._render()

    def _schedule(self):
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(120, self._render)

    def _render(self):
        self._after = None
        if not self._path:
            self.configure(image="", text="")
            return
        w, h = self.winfo_width() - 8, self.winfo_height() - 8
        if w < 50 or h < 50:
            w, h = 500, 650
        try:
            self._photo = load_preview(self._path, w, h)
            self.configure(image=self._photo, text="")
        except Exception as e:  # noqa: BLE001
            self.configure(image="", text=f"Can't preview image:\n{e}")


class App:
    def __init__(self):
        self.root = TkinterDnD.Tk()
        self.root.title("TextIngester - handwriting to Word")
        self.root.geometry("1350x820")
        self.root.minsize(1000, 600)

        self.store = Store(APP_DIR)
        self.events = queue.Queue()
        self.queue_paths = []        # document order
        self.pages = {}              # path -> Page
        self.current = None          # path shown in review pane
        self.busy = False
        self.last_saved = None
        self.saved_snapshot = {}     # path -> text at last save (for the quit warning)

        style = ttk.Style(self.root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Samples.Treeview", rowheight=64)

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=6, pady=(6, 0))
        self.tab_tx = ttk.Frame(nb)
        self.tab_tr = ttk.Frame(nb)
        nb.add(self.tab_tx, text="  Transcribe  ")
        nb.add(self.tab_tr, text="  Train my handwriting  ")
        self._build_transcribe_tab()
        self._build_training_tab()

        bar = ttk.Frame(self.root)
        bar.pack(fill="x", padx=8, pady=4)
        self.ollama_status = ttk.Label(bar, text="Checking Ollama…", cursor="hand2")
        self.ollama_status.pack(side="left")
        self.ollama_status.bind("<Button-1>", lambda e: self.check_ollama())
        ttk.Label(bar, text=f"samples & learning data: {self.store.dir}", foreground="#777").pack(side="right")

        self.root.after(100, self._poll_events)
        self.check_ollama()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # =============================== background work ===============================
    def run_bg(self, fn, on_done, on_error):
        def worker():
            try:
                result = fn()
            except Exception as e:  # noqa: BLE001
                self.events.put((on_error, e))
            else:
                self.events.put((on_done, result))
        threading.Thread(target=worker, daemon=True).start()

    def _poll_events(self):
        try:
            while True:
                callback, arg = self.events.get_nowait()
                callback(arg)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_events)

    def check_ollama(self):
        self.ollama_status.configure(text="Checking Ollama…", foreground="#777")

        def done(res):
            ok, msg = res
            self.ollama_status.configure(text=("● " if ok else "✖ ") + msg + ("" if ok else "  (click to recheck)"),
                                         foreground="#1a7f37" if ok else "#c00000")
        self.run_bg(engine.check_ollama, done, lambda e: done((False, str(e))))

    # =============================== Transcribe tab ===============================
    def _build_transcribe_tab(self):
        pw = ttk.PanedWindow(self.tab_tx, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=4, pady=4)

        # ---- left: drop zone + queue ----
        left = ttk.Frame(pw, padding=4)
        pw.add(left, weight=1)

        self.drop_zone = tk.Label(left, text="Drop handwriting photos here\n\n(or click to browse)",
                                  relief="groove", bd=2, bg="#f3f6fb", fg="#345", height=6,
                                  font=("Segoe UI", 11), cursor="hand2")
        self.drop_zone.pack(fill="x")
        self.drop_zone.bind("<Button-1>", lambda e: self.browse_files())
        self.drop_zone.drop_target_register(DND_FILES)
        self.drop_zone.dnd_bind("<<Drop>>", self._on_drop_queue)
        self.drop_zone.dnd_bind("<<DropEnter>>", lambda e: (self.drop_zone.configure(bg="#dce8fb"), e.action)[1])
        self.drop_zone.dnd_bind("<<DropLeave>>", lambda e: (self.drop_zone.configure(bg="#f3f6fb"), e.action)[1])

        ttk.Label(left, text="Pages (in document order):").pack(anchor="w", pady=(8, 2))
        lf = ttk.Frame(left)
        lf.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(lf, activestyle="none", font=("Segoe UI", 10), exportselection=False)
        sb = ttk.Scrollbar(lf, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.listbox.bind("<<ListboxSelect>>", self._on_list_select)
        self.listbox.drop_target_register(DND_FILES)
        self.listbox.dnd_bind("<<Drop>>", self._on_drop_queue)

        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=4)
        for text, cmd in (("▲ Up", lambda: self.move(-1)), ("▼ Down", lambda: self.move(1)),
                          ("Remove", self.remove_selected), ("Clear", self.clear_all)):
            ttk.Button(btns, text=text, command=cmd, width=8).pack(side="left", padx=1)

        act = ttk.Frame(left)
        act.pack(fill="x", pady=(6, 0))
        self.btn_transcribe = ttk.Button(act, text="Transcribe new pages", command=self.transcribe_pending)
        self.btn_transcribe.pack(side="left", fill="x", expand=True)
        self.btn_redo = ttk.Button(act, text="Redo selected", command=self.redo_selected)
        self.btn_redo.pack(side="left", padx=(4, 0))
        self.progress = ttk.Progressbar(left, mode="determinate")
        self.progress.pack(fill="x", pady=(6, 2))
        self.status = ttk.Label(left, text="Add some photos to get started.", wraplength=320)
        self.status.pack(anchor="w")

        # ---- right: review pane ----
        right = ttk.Frame(pw, padding=4)
        pw.add(right, weight=4)

        nav = ttk.Frame(right)
        nav.pack(fill="x")
        ttk.Button(nav, text="◀ Prev", command=lambda: self.step_page(-1)).pack(side="left")
        ttk.Button(nav, text="Next ▶", command=lambda: self.step_page(1)).pack(side="left", padx=4)
        self.page_label = ttk.Label(nav, text="No page selected", font=("Segoe UI", 10, "bold"))
        self.page_label.pack(side="left", padx=10)
        ttk.Button(nav, text="Revert to model text", command=self.revert_page).pack(side="right")

        split = ttk.PanedWindow(right, orient="horizontal")
        split.pack(fill="both", expand=True, pady=4)
        self.preview = ImagePreview(split, relief="sunken")
        split.add(self.preview, weight=1)
        tf = ttk.Frame(split)
        split.add(tf, weight=1)
        ttk.Label(tf, text="Check and fix the text. Your fixes teach the app your handwriting.",
                  foreground="#555").pack(anchor="w")
        self.text = tk.Text(tf, wrap="word", undo=True, font=("Segoe UI", 11), padx=8, pady=6)
        tsb = ttk.Scrollbar(tf, command=self.text.yview)
        self.text.configure(yscrollcommand=tsb.set)
        self.text.pack(side="left", fill="both", expand=True)
        tsb.pack(side="right", fill="y")
        self.text.configure(state="disabled")

        save = ttk.Frame(right)
        save.pack(fill="x")
        self.var_learn = tk.BooleanVar(value=self.store.settings["learn_from_corrections"])
        self.var_names = tk.BooleanVar(value=self.store.settings["include_filenames"])
        ttk.Checkbutton(save, text="Learn from my corrections", variable=self.var_learn,
                        command=lambda: self.store.set_setting("learn_from_corrections",
                                                               self.var_learn.get())).pack(side="left")
        ttk.Label(save, text="· keep").pack(side="left", padx=(6, 2))
        self.var_pct = tk.IntVar(value=self.store.settings["learn_percent"])
        pct = ttk.Spinbox(save, from_=0, to=100, increment=10, width=5, textvariable=self.var_pct,
                          command=self._save_pct)
        pct.pack(side="left")
        pct.bind("<FocusOut>", lambda e: self._save_pct())
        ttk.Label(save, text="% of corrected pages as samples").pack(side="left", padx=(2, 0))
        ttk.Checkbutton(save, text="Put file names in document", variable=self.var_names,
                        command=lambda: self.store.set_setting("include_filenames",
                                                               self.var_names.get())).pack(side="left", padx=10)
        self.btn_open = ttk.Button(save, text="Open document", command=self.open_last, state="disabled")
        self.btn_open.pack(side="right")
        self.btn_save = ttk.Button(save, text="Save to Word…", command=self.save_docx)
        self.btn_save.pack(side="right", padx=4)

    # ---- queue management ----
    def _on_drop_queue(self, event):
        self.drop_zone.configure(bg="#f3f6fb")
        self.add_files(self.root.tk.splitlist(event.data))
        return event.action

    def browse_files(self):
        paths = filedialog.askopenfilenames(
            title="Choose handwriting photos",
            filetypes=[("Images", " ".join("*" + e for e in sorted(IMAGE_EXTS))), ("All files", "*.*")])
        self.add_files(paths)

    def _expand(self, paths):
        out = []
        for p in paths:
            if os.path.isdir(p):
                out += sorted(os.path.join(p, f) for f in os.listdir(p))
            else:
                out.append(p)
        return out

    def add_files(self, paths):
        added, skipped = 0, 0
        for p in self._expand(paths):
            p = os.path.normpath(p)
            if not is_image(p):
                skipped += 1
                continue
            if p in self.queue_paths:
                continue
            self.queue_paths.append(p)
            added += 1
        self.refresh_list()
        msg = f"Added {added} photo(s)."
        if skipped:
            msg += f" Skipped {skipped} non-image file(s)."
        if added:
            msg += " Click 'Transcribe new pages'."
        self.status.configure(text=msg)

    def refresh_list(self):
        sel = self.selected_path()
        self.listbox.delete(0, "end")
        for i, p in enumerate(self.queue_paths, 1):
            pg = self.pages.get(p)
            if pg is None:
                mark = "○"
            elif pg.error:
                mark = "✖"
            elif pg.text == "…":
                mark = "…"
            else:
                mark = "✎" if pg.text.strip() != pg.model_text.strip() else "✓"
            self.listbox.insert("end", f" {mark}  {i}. {os.path.basename(p)}")
        if sel in self.queue_paths:
            idx = self.queue_paths.index(sel)
            self.listbox.selection_set(idx)
            self.listbox.see(idx)

    def selected_path(self):
        sel = self.listbox.curselection()
        return self.queue_paths[sel[0]] if sel and sel[0] < len(self.queue_paths) else None

    def move(self, delta):
        if self.busy:
            return
        p = self.selected_path()
        if not p:
            return
        i = self.queue_paths.index(p)
        j = i + delta
        if 0 <= j < len(self.queue_paths):
            self.queue_paths[i], self.queue_paths[j] = self.queue_paths[j], self.queue_paths[i]
            self.refresh_list()
            self._update_page_label()

    def remove_selected(self):
        if self.busy:
            return
        p = self.selected_path()
        if not p:
            return
        self.sync_text()
        self.queue_paths.remove(p)
        self.pages.pop(p, None)
        if self.current == p:
            self.show_page(None)
        self.refresh_list()

    def clear_all(self):
        if self.busy or not self.queue_paths:
            return
        if any(pg.text.strip() != pg.model_text.strip() for pg in self.pages.values()) and \
                not messagebox.askyesno("Clear", "You have edited pages that aren't saved. Clear anyway?"):
            return
        self.queue_paths.clear()
        self.pages.clear()
        self.show_page(None)
        self.refresh_list()
        self.status.configure(text="Cleared.")

    # ---- review pane ----
    def _on_list_select(self, _e):
        p = self.selected_path()
        if p and p != self.current:
            self.show_page(p)

    def sync_text(self):
        """Store the text box contents back into the current page."""
        if self.current and self.current in self.pages and str(self.text.cget("state")) == "normal":
            self.pages[self.current].text = self.text.get("1.0", "end-1c")

    def show_page(self, path):
        self.sync_text()
        self.current = path
        self.preview.show(path)
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        pg = self.pages.get(path) if path else None
        if pg and not pg.error and pg.text != "…":
            self.text.insert("1.0", pg.text)
            self.text.edit_reset()
        else:
            if pg and pg.error:
                self.text.insert("1.0", f"Could not transcribe this page:\n{pg.error}")
            elif pg:
                self.text.insert("1.0", "Transcribing…")
            elif path:
                self.text.insert("1.0", "Not transcribed yet. Click 'Transcribe new pages'.")
            self.text.configure(state="disabled")
        self._update_page_label()
        self.refresh_list()

    def _update_page_label(self):
        if self.current in self.queue_paths:
            i = self.queue_paths.index(self.current) + 1
            self.page_label.configure(
                text=f"Page {i} of {len(self.queue_paths)} · {os.path.basename(self.current)}")
        else:
            self.page_label.configure(text="No page selected")

    def step_page(self, delta):
        if not self.queue_paths:
            return
        i = self.queue_paths.index(self.current) + delta if self.current in self.queue_paths else 0
        i = max(0, min(len(self.queue_paths) - 1, i))
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(i)
        self.show_page(self.queue_paths[i])

    def revert_page(self):
        pg = self.pages.get(self.current)
        if pg and not pg.error and pg.text != "…":
            pg.text = pg.model_text
            self.text.delete("1.0", "end")
            self.text.insert("1.0", pg.text)
            self.refresh_list()

    # ---- transcription ----
    def transcribe_pending(self):
        todo = [p for p in self.queue_paths if p not in self.pages or self.pages[p].error]
        if not todo:
            self.status.configure(text="Nothing new to transcribe." if self.queue_paths
                                  else "Add some photos first.")
            return
        self._run_transcription(todo)

    def redo_selected(self):
        p = self.selected_path()
        if not p:
            self.status.configure(text="Select a page in the list first.")
            return
        pg = self.pages.get(p)
        if pg and pg.text.strip() != pg.model_text.strip() and \
                not messagebox.askyesno("Redo", "This page has your edits. Re-transcribe and lose them?"):
            return
        self._run_transcription([p])

    def _set_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for b in (self.btn_transcribe, self.btn_redo, self.btn_save):
            b.configure(state=state)

    def _run_transcription(self, paths):
        if self.busy:
            return
        self.sync_text()
        if self.current in paths:
            self.text.configure(state="disabled")   # so show_page() won't copy old text into the new Page
        self._set_busy(True)
        self.progress.configure(maximum=len(paths), value=0)
        for p in paths:
            pg = Page(p)
            pg.text = "…"
            self.pages[p] = pg
        self.refresh_list()
        if self.current in paths:
            self.show_page(self.current)

        self._tx_started = time.monotonic()

        def work():
            for n, p in enumerate(paths, 1):
                self.events.put((self._on_tx_progress, (n, len(paths), p)))
                try:
                    text = engine.transcribe(p, self.store)
                    self.events.put((self._on_tx_page, (p, text, None)))
                except Exception as e:  # noqa: BLE001
                    self.events.put((self._on_tx_page, (p, "", str(e))))
            self.events.put((self._on_tx_finished, len(paths)))

        threading.Thread(target=work, daemon=True).start()

    def _on_tx_progress(self, arg):
        n, total, p = arg
        self.progress.configure(value=n - 1)
        msg = f"Reading page {n} of {total}: {os.path.basename(p)}…"
        if n > 1:
            per = (time.monotonic() - self._tx_started) / (n - 1)
            msg += f"  (~{per:.0f}s/page, ~{per * (total - n + 1):.0f}s left)"
        self.status.configure(text=msg)

    def _on_tx_page(self, arg):
        p, text, err = arg
        pg = self.pages.get(p)
        if pg is None:   # removed meanwhile
            return
        pg.model_text, pg.text, pg.error = text, text, err
        self.progress.step(1)
        if self.current is None or self.current == p:
            idx = self.queue_paths.index(p) if p in self.queue_paths else None
            if idx is not None:
                self.listbox.selection_clear(0, "end")
                self.listbox.selection_set(idx)
            self.show_page(p)
        else:
            self.refresh_list()

    def _on_tx_finished(self, total):
        self._set_busy(False)
        errors = sum(1 for p in self.queue_paths if self.pages.get(p) and self.pages[p].error)
        per = (time.monotonic() - self._tx_started) / max(1, total)
        msg = (f"Done: {total} page(s) read, ~{per:.0f}s per page with "
               f"{self.store.settings['num_examples']} example(s).")
        if errors:
            msg += f" {errors} failed (select and 'Redo selected')."
        msg += " Review the text, then Save to Word."
        self.status.configure(text=msg)

    # ---- saving & learning ----
    def save_docx(self):
        if self.busy:
            return
        self.sync_text()
        if not self.queue_paths:
            messagebox.showinfo("Save", "Add and transcribe some photos first.")
            return
        done = [p for p in self.queue_paths if p in self.pages and self.pages[p].text != "…"]
        missing = len(self.queue_paths) - len(done)
        if not done:
            messagebox.showinfo("Save", "Nothing transcribed yet. Click 'Transcribe new pages'.")
            return
        if missing and not messagebox.askyesno(
                "Save", f"{missing} page(s) haven't been transcribed yet. Save without them?"):
            return
        default = f"Transcription_{datetime.date.today():%Y-%m-%d}.docx"
        initial_dir = os.path.dirname(done[0])
        out = filedialog.asksaveasfilename(title="Save Word document", defaultextension=".docx",
                                           initialfile=default, initialdir=initial_dir,
                                           filetypes=[("Word document", "*.docx")])
        if not out:
            return
        pages = [(p, self.pages[p].text, self.pages[p].error) for p in done]
        try:
            docx_out.build_docx(pages, out, include_filenames=self.var_names.get())
        except PermissionError:
            messagebox.showerror("Save", "Couldn't write the file. Is it open in Word?")
            return
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Save", f"Couldn't save the document:\n{e}")
            return
        self.last_saved = out
        self.saved_snapshot = {p: self.pages[p].text for p in done}
        self.btn_open.configure(state="normal")

        learned_pages, fixes = (self._learn(done) if self.var_learn.get() else (0, 0))
        msg = f"Saved {len(done)} page(s) to {os.path.basename(out)}."
        if learned_pages or fixes:
            msg += f" Learned {fixes} word fix(es); added {learned_pages} page(s) as samples."
        self.status.configure(text=msg)

    def _save_pct(self):
        try:
            v = max(0, min(100, int(self.var_pct.get())))
        except (tk.TclError, ValueError):
            v = self.store.settings["learn_percent"]
        self.var_pct.set(v)
        self.store.set_setting("learn_percent", v)

    def _learn(self, paths):
        """Word fixes are learned from every corrected page (cheap).
        Only the top N% most-corrected pages are kept as new samples."""
        self._save_pct()
        fixes = 0
        candidates = []
        for p in paths:
            pg = self.pages[p]
            if pg.error or pg.text.strip() == pg.model_text.strip():
                continue
            if pg.learned_text is not None and pg.learned_text.strip() == pg.text.strip():
                continue   # already learned this exact correction
            # Only count word fixes once per page; later re-edits just update the sample.
            if pg.learned_text is None:
                fixes += len(self.store.learn_from_edit(pg.model_text, pg.text))
            pg.learned_text = pg.text
            if pg.sample_id and self.store.get_sample(pg.sample_id):
                self.store.update_sample(pg.sample_id, text=pg.text)   # already a sample: keep it current
            else:
                similarity = difflib.SequenceMatcher(None, pg.model_text, pg.text).ratio()
                candidates.append((similarity, p))

        pct = self.store.settings["learn_percent"]
        keep = math.ceil(len(candidates) * pct / 100) if pct > 0 else 0
        candidates.sort()   # least similar = most corrected = most to learn from
        added = 0
        for _, p in candidates[:keep]:
            try:
                self.pages[p].sample_id = self.store.add_sample(p, self.pages[p].text, source="correction")
                added += 1
            except Exception:  # noqa: BLE001
                continue
        if added or fixes:
            self.refresh_samples()
            self.refresh_fixes()
        return added, fixes

    def open_last(self):
        if self.last_saved and os.path.exists(self.last_saved):
            os.startfile(self.last_saved)

    # =============================== Training tab ===============================
    def _build_training_tab(self):
        pw = ttk.PanedWindow(self.tab_tr, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=4, pady=4)

        # ---- left: samples ----
        left = ttk.Frame(pw, padding=4)
        pw.add(left, weight=3)
        ttk.Label(left, text="Handwriting samples", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(left, foreground="#555", wraplength=650, justify="left", text=(
            "Photos of your handwriting with the correct text. The app shows the model a few of these "
            "with every page so it learns your letters. Pinned samples (★) are always used first, then the "
            "newest, and the app always tries to include both a cursive and a print sample. Pages you "
            "correct before saving are added here automatically as 'mixed'; tag them via Edit. Drop "
            "photos on the list to add samples. Short crops (a few lines) work well and are faster than "
            "whole pages.")).pack(anchor="w", pady=(0, 4))
        self.style_counts_label = ttk.Label(left, text="")
        self.style_counts_label.pack(anchor="w", pady=(0, 4))

        tf = ttk.Frame(left)
        tf.pack(fill="both", expand=True)
        self.samples_tree = ttk.Treeview(tf, columns=("pin", "style", "source", "text", "date"),
                                         style="Samples.Treeview", selectmode="browse")
        t = self.samples_tree
        t.heading("#0", text="Image")
        t.heading("pin", text="★")
        t.heading("style", text="Style")
        t.column("style", width=70, stretch=False)
        t.heading("source", text="From")
        t.heading("text", text="Text")
        t.heading("date", text="Added")
        t.column("#0", width=90, stretch=False)
        t.column("pin", width=30, stretch=False, anchor="center")
        t.column("source", width=80, stretch=False)
        t.column("text", width=360)
        t.column("date", width=120, stretch=False)
        ssb = ttk.Scrollbar(tf, command=t.yview)
        t.configure(yscrollcommand=ssb.set)
        t.pack(side="left", fill="both", expand=True)
        ssb.pack(side="right", fill="y")
        t.bind("<Double-1>", lambda e: self.edit_sample())
        t.drop_target_register(DND_FILES)
        t.dnd_bind("<<Drop>>", self._on_drop_samples)
        self._thumbs = {}

        b = ttk.Frame(left)
        b.pack(fill="x", pady=4)
        ttk.Button(b, text="Add sample…", command=self.add_sample_dialog).pack(side="left")
        ttk.Button(b, text="Edit", command=self.edit_sample).pack(side="left", padx=2)
        ttk.Button(b, text="Pin / Unpin", command=self.toggle_pin).pack(side="left", padx=2)
        ttk.Button(b, text="Delete", command=self.delete_sample).pack(side="left", padx=2)
        ttk.Label(b, text="Examples sent per page:").pack(side="left", padx=(20, 4))
        self.var_k = tk.IntVar(value=self.store.settings["num_examples"])
        sp = ttk.Spinbox(b, from_=0, to=8, width=4, textvariable=self.var_k, command=self._save_k)
        sp.pack(side="left")
        sp.bind("<FocusOut>", lambda e: self._save_k())
        ttk.Label(b, text="(more = better match, slower)", foreground="#777").pack(side="left", padx=4)

        # ---- right: style + fixes ----
        right = ttk.Frame(pw, padding=4)
        pw.add(right, weight=2)
        ttk.Label(right, text="How I format my notes", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(right, foreground="#555", wraplength=420, justify="left", text=(
            "Plain notes for the model, e.g. \"A dash at the start of a line is a bullet. Underlined lines "
            "are headings. w/ means with. Dates are written 12/7.\"")).pack(anchor="w", pady=(0, 4))
        self.style_text = tk.Text(right, wrap="word", height=9, font=("Segoe UI", 10), padx=6, pady=4)
        self.style_text.pack(fill="x")
        self.style_text.insert("1.0", self.store.style)
        sb = ttk.Frame(right)
        sb.pack(fill="x", pady=4)
        ttk.Button(sb, text="Save note", command=self.save_style).pack(side="left")
        self.btn_suggest = ttk.Button(sb, text="Suggest from samples", command=self.suggest_style)
        self.btn_suggest.pack(side="left", padx=4)
        self.style_status = ttk.Label(sb, text="", foreground="#555")
        self.style_status.pack(side="left", padx=4)

        ttk.Label(right, text="Learned word fixes", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(12, 0))
        ttk.Label(right, foreground="#555", wraplength=420, justify="left", text=(
            "Words the model misread and you corrected. All of them are given to the model as hints. Any fix "
            "seen 2 or more times is also applied automatically.")).pack(anchor="w", pady=(0, 4))
        ff = ttk.Frame(right)
        ff.pack(fill="both", expand=True)
        self.fix_tree = ttk.Treeview(ff, columns=("wrong", "right", "count"), show="headings", height=8)
        for col, label, w in (("wrong", "Model read", 140), ("right", "Actually", 140), ("count", "Times", 60)):
            self.fix_tree.heading(col, text=label)
            self.fix_tree.column(col, width=w, stretch=col != "count")
        fsb = ttk.Scrollbar(ff, command=self.fix_tree.yview)
        self.fix_tree.configure(yscrollcommand=fsb.set)
        self.fix_tree.pack(side="left", fill="both", expand=True)
        fsb.pack(side="right", fill="y")
        ttk.Button(right, text="Remove fix", command=self.remove_fix).pack(anchor="w", pady=4)

        self.refresh_samples()
        self.refresh_fixes()

    def _save_k(self):
        try:
            k = max(0, min(8, int(self.var_k.get())))
        except (tk.TclError, ValueError):
            k = self.store.settings["num_examples"]
        self.var_k.set(k)
        self.store.set_setting("num_examples", k)

    def refresh_samples(self):
        t = self.samples_tree
        sel = t.selection()
        t.delete(*t.get_children())
        self._thumbs.clear()
        samples = sorted(self.store.samples, key=lambda s: s["created"], reverse=True)
        samples.sort(key=lambda s: not s.get("pinned"))
        for s in samples:
            try:
                img = Image.open(self.store.sample_path(s)).convert("RGB")
                img.thumbnail((84, 58))
                self._thumbs[s["id"]] = ImageTk.PhotoImage(img)
            except Exception:  # noqa: BLE001
                self._thumbs[s["id"]] = ""
            snippet = " ".join(s["text"].split())[:140]
            t.insert("", "end", iid=s["id"], image=self._thumbs[s["id"]],
                     values=("★" if s.get("pinned") else "", s.get("style", "mixed"), s.get("source", ""),
                             snippet, s["created"].replace("T", " ")[:16]))
        for iid in sel:
            if t.exists(iid):
                t.selection_set(iid)

        c = self.store.style_counts()
        msg = f"{len(self.store.samples)} samples: {c['cursive']} cursive · {c['print']} print · {c['mixed']} mixed"
        warn = ""
        if self.store.samples and (c["cursive"] == 0 or c["print"] == 0):
            missing = "cursive" if c["cursive"] == 0 else "print"
            warn = f"   ⚠ Add at least one {missing} sample so the model sees both of your styles."
        self.style_counts_label.configure(text=msg + warn, foreground="#b35c00" if warn else "#555")

    def refresh_fixes(self):
        self.fix_tree.delete(*self.fix_tree.get_children())
        for wrong, right, count in self.store.top_fixes(limit=1000):
            self.fix_tree.insert("", "end", iid=wrong, values=(wrong, right, count))

    def _selected_sample(self):
        sel = self.samples_tree.selection()
        return self.store.get_sample(sel[0]) if sel else None

    def _on_drop_samples(self, event):
        paths = [os.path.normpath(p) for p in self._expand(self.root.tk.splitlist(event.data)) if is_image(p)]

        def open_dialogs():   # run after the drop handler returns, so Explorer's drag isn't blocked
            for p in paths:
                self.sample_dialog(image_path=p)
        self.root.after(50, open_dialogs)
        return event.action

    def add_sample_dialog(self):
        paths = filedialog.askopenfilenames(
            title="Choose photos of your handwriting",
            filetypes=[("Images", " ".join("*" + e for e in sorted(IMAGE_EXTS))), ("All files", "*.*")])
        for p in paths:
            self.sample_dialog(image_path=p)

    def edit_sample(self):
        s = self._selected_sample()
        if s:
            self.sample_dialog(sample=s)

    def toggle_pin(self):
        s = self._selected_sample()
        if s:
            self.store.update_sample(s["id"], pinned=not s.get("pinned"))
            self.refresh_samples()

    def delete_sample(self):
        s = self._selected_sample()
        if s and messagebox.askyesno("Delete sample", "Delete this handwriting sample?"):
            self.store.delete_sample(s["id"])
            self.refresh_samples()

    def remove_fix(self):
        for iid in self.fix_tree.selection():
            self.store.delete_fix(iid)
        self.refresh_fixes()

    def save_style(self):
        self.store.set_style(self.style_text.get("1.0", "end-1c"))
        self.style_status.configure(text="Saved.")

    def suggest_style(self):
        self.btn_suggest.configure(state="disabled")
        self.style_status.configure(text="Asking the model…")

        def done(text):
            self.btn_suggest.configure(state="normal")
            current = self.style_text.get("1.0", "end-1c").strip()
            if current:
                self.style_text.insert("end", "\n\nSuggested:\n" + text)
            else:
                self.style_text.insert("1.0", text)
            self.style_status.configure(text="Review it, then click Save note.")

        def fail(e):
            self.btn_suggest.configure(state="normal")
            self.style_status.configure(text="")
            messagebox.showerror("Suggest", str(e))

        self.run_bg(lambda: engine.suggest_style(self.store), done, fail)

    def sample_dialog(self, image_path=None, sample=None):
        """Modal dialog: image on the left, correct text on the right."""
        path = image_path or self.store.sample_path(sample)
        win = tk.Toplevel(self.root)
        win.title("Handwriting sample")
        win.geometry("1100x700")
        win.transient(self.root)

        top = ttk.Frame(win, padding=6)
        top.pack(fill="both", expand=True)
        split = ttk.PanedWindow(top, orient="horizontal")
        split.pack(fill="both", expand=True)
        pv = ImagePreview(split, relief="sunken")
        split.add(pv, weight=1)
        rf = ttk.Frame(split)
        split.add(rf, weight=1)
        ttk.Label(rf, wraplength=480, justify="left", foreground="#555", text=(
            "Type exactly what this handwriting says, using the same layout as the page "
            "(# heading, - bullet, 1. numbered). Or click Auto-draft and just fix the mistakes.")).pack(anchor="w")
        txt = tk.Text(rf, wrap="word", undo=True, font=("Segoe UI", 11), padx=8, pady=6)
        txt.pack(fill="both", expand=True, pady=4)
        if sample:
            txt.insert("1.0", sample["text"])
        pv.after(50, lambda: pv.show(path))

        style_row = ttk.Frame(rf)
        style_row.pack(fill="x")
        ttk.Label(style_row, text="Written in:").pack(side="left")
        var_style = tk.StringVar(value=sample.get("style", "mixed") if sample else "mixed")
        for value, label in (("cursive", "Cursive"), ("print", "Print"), ("mixed", "Both / mixed")):
            ttk.Radiobutton(style_row, text=label, value=value, variable=var_style).pack(side="left", padx=6)

        bar = ttk.Frame(win, padding=6)
        bar.pack(fill="x")
        st = ttk.Label(bar, text="")
        st.pack(side="left")

        def autodraft():
            if txt.get("1.0", "end-1c").strip() and not messagebox.askyesno(
                    "Auto-draft", "Replace the current text with the model's reading?", parent=win):
                return
            btn_draft.configure(state="disabled")
            st.configure(text="Reading handwriting…")

            def done(text):
                if not win.winfo_exists():
                    return
                btn_draft.configure(state="normal")
                txt.delete("1.0", "end")
                txt.insert("1.0", text)
                st.configure(text="Now fix any mistakes, then Save.")

            def fail(e):
                if not win.winfo_exists():
                    return
                btn_draft.configure(state="normal")
                st.configure(text="")
                messagebox.showerror("Auto-draft", str(e), parent=win)

            self.run_bg(lambda: engine.transcribe(path, self.store,
                                                  exclude_id=sample["id"] if sample else None),
                        done, fail)

        def save():
            text = txt.get("1.0", "end-1c").strip()
            if not text:
                messagebox.showwarning("Sample", "Type the text for this sample first.", parent=win)
                return
            try:
                if sample:
                    self.store.update_sample(sample["id"], text=text, style=var_style.get())
                else:
                    self.store.add_sample(path, text, source="manual", style=var_style.get())
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Sample", f"Couldn't save sample:\n{e}", parent=win)
                return
            self.refresh_samples()
            win.destroy()

        ttk.Button(bar, text="Cancel", command=win.destroy).pack(side="right")
        ttk.Button(bar, text="Save sample", command=save).pack(side="right", padx=4)
        btn_draft = ttk.Button(bar, text="Auto-draft", command=autodraft)
        btn_draft.pack(side="right", padx=4)

        win.grab_set()
        txt.focus_set()
        self.root.wait_window(win)

    # =============================== misc ===============================
    def _on_close(self):
        self.sync_text()
        unsaved = [p for p, pg in self.pages.items()
                   if not pg.error and pg.text != "…" and self.saved_snapshot.get(p) != pg.text]
        if unsaved and not messagebox.askyesno("Quit", "You haven't saved a Word document yet. Quit anyway?"):
            return
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().run()
