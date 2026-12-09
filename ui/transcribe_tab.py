"""Transcribe tab: queue photos, run the model, review/fix the text, save to Word."""

import datetime
import os
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from core import docx_out, engine, learning
from core.pages import PageQueue, PageStatus
from . import theme
from .widgets import (CheckSetting, DropZone, HatchRule, ImagePreview, NumberSetting, add_drop_target,
                      ask_image_files, scrolled, split_evenly)

STATUS_MARKS = {PageStatus.PENDING: "○", PageStatus.WORKING: "…", PageStatus.ERROR: "✖"}


class TranscribeTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.store = app.store
        self.queue = PageQueue()
        self.current = None          # Page shown in the review pane
        self.busy = False
        self.last_saved = None
        self._started = 0.0

        pw = ttk.PanedWindow(self, orient="horizontal")
        pw.pack(fill="both", expand=True, padx=4, pady=4)
        pw.add(self._build_queue_panel(pw), weight=1)
        pw.add(self._build_review_panel(pw), weight=4)

    # =============================== layout ===============================
    def _build_queue_panel(self, parent):
        left = ttk.Frame(parent, padding=(10, 12, 8, 8))
        DropZone(left, "Drop handwriting here", "photos or a folder · or click to browse",
                 on_paths=self.add_files, on_click=self.browse_files).pack(fill="x")

        ttk.Label(left, text="Pages", style="Heading.TLabel").pack(anchor="w", pady=(14, 0))
        ttk.Label(left, text="in document order", style="Small.TLabel").pack(anchor="w", pady=(0, 4))
        frame, self.listbox = scrolled(left, tk.Listbox, exportselection=False)
        theme.style_listbox(self.listbox)
        frame.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_list_select)
        add_drop_target(self.listbox, self.add_files)

        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=4)
        for text, cmd in (("▲ Up", lambda: self.move(-1)), ("▼ Down", lambda: self.move(1)),
                          ("Remove", self.remove_selected), ("Clear", self.clear_all)):
            ttk.Button(btns, text=text, command=cmd, width=8).pack(side="left", padx=1)

        act = ttk.Frame(left)
        act.pack(fill="x", pady=(10, 0))
        self.btn_transcribe = ttk.Button(act, text="Transcribe new pages", style="Primary.TButton",
                                         command=self.transcribe_pending)
        self.btn_transcribe.pack(side="left", fill="x", expand=True)
        self.btn_redo = ttk.Button(act, text="Redo selected", command=self.redo_selected)
        self.btn_redo.pack(side="left", padx=(6, 0))
        self.progress = ttk.Progressbar(left, mode="determinate")
        self.progress.pack(fill="x", pady=(10, 4))
        self.status = ttk.Label(left, text="Add some photos to get started.", style="Muted.TLabel",
                                wraplength=330)
        self.status.pack(anchor="w")
        return left

    def _build_review_panel(self, parent):
        right = ttk.Frame(parent, padding=(8, 12, 10, 8))

        nav = ttk.Frame(right)
        nav.pack(fill="x")
        ttk.Button(nav, text="‹ Prev", width=7, command=lambda: self.step_page(-1)).pack(side="left")
        ttk.Button(nav, text="Next ›", width=7, command=lambda: self.step_page(1)).pack(side="left", padx=6)
        self.page_label = ttk.Label(nav, text="No page selected", style="PageTitle.TLabel")
        self.page_label.pack(side="left", padx=12)
        ttk.Button(nav, text="Revert to model text", command=self.revert_page).pack(side="right")

        # bottom bar is packed before the split so it never gets squeezed out on short windows
        save = ttk.Frame(right)
        save.pack(side="bottom", fill="x")
        HatchRule(right, height=7, spacing=6, color=theme.RULE).pack(side="bottom", fill="x", pady=(0, 8))

        split = ttk.PanedWindow(right, orient="horizontal")
        split.pack(fill="both", expand=True, pady=10)
        self.preview = ImagePreview(split, placeholder_text="Choose a page to review it here")
        split.add(self.preview, weight=1)
        tf = ttk.Frame(split, padding=(6, 0, 0, 0))
        split.add(tf, weight=1)
        split_evenly(split)
        ttk.Label(tf, text="Check and fix the text. Your fixes teach the app your handwriting.",
                  style="Small.TLabel").pack(anchor="w", pady=(0, 4))
        frame, self.text = scrolled(tf, tk.Text, wrap="word", undo=True, state="disabled", width=30, height=10)
        theme.style_text(self.text)
        frame.pack(fill="both", expand=True)
        self.learn_check = CheckSetting(save, self.store, "learn_from_corrections", "Learn from my corrections")
        self.learn_check.pack(side="left")
        ttk.Label(save, text="· keep").pack(side="left", padx=(6, 2))
        self.learn_pct = NumberSetting(save, self.store, "learn_percent", 0, 100, increment=10)
        self.learn_pct.pack(side="left")
        ttk.Label(save, text="% of corrected pages as samples").pack(side="left", padx=(2, 0))
        self.names_check = CheckSetting(save, self.store, "include_filenames", "Put file names in document")
        self.names_check.pack(side="left", padx=10)
        self.btn_open = ttk.Button(save, text="Open document", command=self.open_last, state="disabled")
        self.btn_open.pack(side="right")
        self.btn_save = ttk.Button(save, text="Save to Word…", style="Primary.TButton", command=self.save_docx)
        self.btn_save.pack(side="right", padx=6)
        return right

    # =============================== page list ===============================
    def browse_files(self):
        self.add_files(ask_image_files(self, "Choose handwriting photos"))

    def add_files(self, paths):
        if not paths:
            return
        added, skipped = self.queue.add(paths)
        self.refresh_list()
        msg = f"Added {added} photo(s)."
        if skipped:
            msg += f" Skipped {skipped} non-image file(s)."
        if added:
            msg += " Click 'Transcribe new pages'."
        self.status.configure(text=msg)

    def refresh_list(self):
        selected = self.selected_page()
        self.listbox.delete(0, "end")
        for i, page in enumerate(self.queue, 1):
            mark = STATUS_MARKS.get(page.status) or ("✎" if page.edited else "✓")
            self.listbox.insert("end", f" {mark}  {i}. {page.name}")
        if selected in self.queue:
            self._select_in_list(selected)

    def selected_page(self):
        sel = self.listbox.curselection()
        return self.queue.pages[sel[0]] if sel and sel[0] < len(self.queue) else None

    def _select_in_list(self, page):
        idx = self.queue.index(page)
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(idx)
        self.listbox.see(idx)

    def move(self, delta):
        page = self.selected_page()
        if self.busy or not page:
            return
        if self.queue.move(page, delta):
            self.refresh_list()
            self._update_page_label()

    def remove_selected(self):
        page = self.selected_page()
        if self.busy or not page:
            return
        self.sync_text()
        self.queue.remove(page)
        if self.current is page:
            self.show_page(None)
        self.refresh_list()

    def clear_all(self):
        if self.busy or not len(self.queue):
            return
        self.sync_text()
        if self.has_unsaved() and not messagebox.askyesno(
                "Clear", "Some pages aren't saved to a Word document yet. Clear anyway?"):
            return
        self.queue.clear()
        self.show_page(None)
        self.refresh_list()
        self.status.configure(text="Cleared.")

    # =============================== review pane ===============================
    def _on_list_select(self, _event):
        page = self.selected_page()
        if page and page is not self.current:
            self.show_page(page)

    def sync_text(self):
        """Copy the text box back into the current page (only editable when the page is DONE)."""
        if self.current and self.current.status is PageStatus.DONE and str(self.text.cget("state")) == "normal":
            self.current.text = self.text.get("1.0", "end-1c")

    def show_page(self, page):
        self.sync_text()
        self.current = page
        self.preview.show(page.path if page else None)
        editable = page is not None and page.status is PageStatus.DONE
        self.text.configure(state="normal", fg=theme.INK if editable else theme.MUTED)
        self.text.delete("1.0", "end")
        if editable:
            self.text.insert("1.0", page.text)
            self.text.edit_reset()
        else:
            if page is None:
                message = ""
            elif page.status is PageStatus.ERROR:
                message = f"Could not transcribe this page:\n{page.error}"
            elif page.status is PageStatus.WORKING:
                message = "Transcribing…"
            else:
                message = "Not transcribed yet. Click 'Transcribe new pages'."
            self.text.insert("1.0", message)
            self.text.configure(state="disabled")
        self._update_page_label()
        self.refresh_list()

    def _update_page_label(self):
        if self.current in self.queue:
            i = self.queue.index(self.current) + 1
            self.page_label.configure(text=f"Page {i} of {len(self.queue)} · {self.current.name}")
        else:
            self.page_label.configure(text="No page selected")

    def step_page(self, delta):
        if not len(self.queue):
            return
        i = self.queue.index(self.current) + delta if self.current in self.queue else 0
        page = self.queue.pages[max(0, min(len(self.queue) - 1, i))]
        self._select_in_list(page)
        self.show_page(page)

    def revert_page(self):
        if self.current and self.current.status is PageStatus.DONE:
            self.current.revert()
            self.text.delete("1.0", "end")
            self.text.insert("1.0", self.current.text)
            self.refresh_list()

    # =============================== transcription ===============================
    def transcribe_pending(self):
        todo = self.queue.needing_work()
        if not todo:
            self.status.configure(text="Nothing new to transcribe." if len(self.queue) else "Add some photos first.")
            return
        self._run(todo)

    def redo_selected(self):
        page = self.selected_page()
        if not page:
            self.status.configure(text="Select a page in the list first.")
            return
        self.sync_text()
        if page.edited and not messagebox.askyesno("Redo", "This page has your edits. Re-transcribe and lose them?"):
            return
        self._run([page])

    def _set_busy(self, busy):
        self.busy = busy
        for b in (self.btn_transcribe, self.btn_redo, self.btn_save):
            b.configure(state="disabled" if busy else "normal")

    def _run(self, pages):
        if self.busy:
            return
        self.sync_text()
        self._set_busy(True)
        self.progress.configure(maximum=len(pages), value=0)
        for page in pages:
            page.start()
        if self.current in pages:
            self.show_page(self.current)     # shows "Transcribing…"
        else:
            self.refresh_list()
        self._started = time.monotonic()

        def work():   # worker thread: only touches pages via call_soon
            for n, page in enumerate(pages, 1):
                if page not in self.queue:
                    continue
                self.app.call_soon(self._on_progress, n, len(pages), page)
                try:
                    self.app.call_soon(self._on_page_done, page, engine.transcribe(page.path, self.store), None)
                except Exception as e:  # noqa: BLE001 - shown on the page
                    self.app.call_soon(self._on_page_done, page, "", e)
            self.app.call_soon(self._on_finished, len(pages))

        threading.Thread(target=work, daemon=True).start()

    def _on_progress(self, n, total, page):
        self.progress.configure(value=n - 1)
        msg = f"Reading page {n} of {total}: {page.name}…"
        if n > 1:
            per = (time.monotonic() - self._started) / (n - 1)
            msg += f"  (~{per:.0f}s/page, ~{per * (total - n + 1):.0f}s left)"
        self.status.configure(text=msg)

    def _on_page_done(self, page, text, error):
        if page not in self.queue:     # removed while it was being read
            return
        if error is None:
            page.finish(text)
        else:
            page.fail(error)
        self.progress.step(1)
        if self.current is None or self.current is page:
            self._select_in_list(page)
            self.show_page(page)
        else:
            self.refresh_list()

    def _on_finished(self, total):
        self._set_busy(False)
        per = (time.monotonic() - self._started) / max(1, total)
        msg = (f"Done: {total} page(s) read, ~{per:.0f}s per page with "
               f"{self.store.settings['num_examples']} example(s).")
        if errors := len(self.queue.errors()):
            msg += f" {errors} failed (select and 'Redo selected')."
        self.status.configure(text=msg + " Review the text, then Save to Word.")

    # =============================== save & learn ===============================
    def save_docx(self):
        if self.busy:
            return
        self.sync_text()
        if not len(self.queue):
            messagebox.showinfo("Save", "Add and transcribe some photos first.")
            return
        pages = self.queue.finished()
        if not pages:
            messagebox.showinfo("Save", "Nothing transcribed yet. Click 'Transcribe new pages'.")
            return
        missing = len(self.queue) - len(pages)
        if missing and not messagebox.askyesno(
                "Save", f"{missing} page(s) haven't been transcribed yet. Save without them?"):
            return
        out = filedialog.asksaveasfilename(
            parent=self, title="Save Word document", defaultextension=".docx",
            initialfile=f"Transcription_{datetime.date.today():%Y-%m-%d}.docx",
            initialdir=os.path.dirname(pages[0].path), filetypes=[("Word document", "*.docx")])
        if not out:
            return
        try:
            docx_out.build_docx([(p.path, p.text, p.error) for p in pages], out,
                                include_filenames=self.names_check.get())
        except PermissionError:
            messagebox.showerror("Save", "Couldn't write the file. Is it open in Word?")
            return
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Save", f"Couldn't save the document:\n{e}")
            return
        self.queue.mark_saved(pages)
        self.last_saved = out
        self.btn_open.configure(state="normal")

        msg = f"Saved {len(pages)} page(s) to {os.path.basename(out)}."
        if self.learn_check.get():
            result = learning.learn_from_pages(self.store, pages, self.learn_pct.commit())
            if result.samples_added or result.fixes_learned:
                msg += (f" Learned {result.fixes_learned} word fix(es); "
                        f"added {result.samples_added} page(s) as samples.")
                self.app.learning_changed()
        self.status.configure(text=msg)

    def open_last(self):
        if self.last_saved and os.path.exists(self.last_saved):
            os.startfile(self.last_saved)

    def has_unsaved(self):
        self.sync_text()
        return self.queue.has_unsaved()
