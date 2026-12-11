# TextIngester

Drag in photos of your handwriting and get a Word document. It runs entirely on your own machine through [Ollama](https://ollama.com), and it learns your handwriting as you correct it.

> **v0.1: an early release.** It was built for its author's own notes and journals, and has been tested on one Windows machine with one person's handwriting. See [Known limitations](#known-limitations) before relying on it.

## Requirements
- **Windows 10/11.** This is the only platform it has been tested on; see [Known limitations](#known-limitations).
- **Python 3.11 or newer.**
- **[Ollama](https://ollama.com)** and the `qwen3-vl:8b-instruct` model. This is a one-time download of about 6 GB.
- **A GPU is strongly recommended.** On an RTX 4080, a page takes about 3–10 seconds. Without a GPU it works, but expect much longer.

## Setup
```
pip install -r requirements.txt
ollama pull qwen3-vl:8b-instruct
```
Make sure Ollama is running, then double-click `run.bat` (or run `python app.py`). The status line at the bottom of the window tells you whether the app can reach Ollama and the model.

## Use
1. **Transcribe tab:** drop photos (or a folder) on the drop zone. Reorder them with Up/Down, since the list order is the page order in the document. Click **Transcribe new pages**.
2. Click a page to check the text next to the photo, and fix any mistakes.
3. Click **Save to Word…**. You get one `.docx`, with a page break between photos. Headings, bullets (dashes or arrows) and numbered lists come out as real Word formatting.

## Teaching it your handwriting (Train tab)
- **Samples:** add a few photos of your writing with the correct text. **Auto-draft** fills in the model's reading so you only have to fix it. Every page is read with a few of your samples shown to the model as examples. Pinned (★) samples are used first, then the newest. You set how many with "Examples sent per page".
- **Cursive and print:** tag each sample as Cursive, Print or Both/mixed. Each page is sent with at least one cursive and one print example whenever you have them, and the model is told that you switch between the two freely. Short crops of a few lines make good samples and are faster than whole pages.
- **Corrections:** when "Learn from my corrections" is on, every word you change is recorded as a learned fix. A fix you've made twice is applied automatically from then on. "Keep N% of corrected pages as samples" decides how many edited pages are also saved as samples, most-corrected first.
- **Formatting note:** describe how you lay out your notes (e.g. "an arrow at the start of a line is a bullet"), or click **Suggest from samples**. The note goes into every prompt.

**Speed:** the time per page depends on *Examples sent per page*, not on how many samples you've saved. The status line shows seconds per page so you can tune it.

## How it reads handwriting
TextIngester doesn't use traditional OCR. Each photo goes to **Qwen3-VL 8B**, an open-weight vision-language model, running locally in Ollama. Alongside it go a few of your own handwriting samples as worked examples, your formatting note, and the word fixes learned from your past corrections. Nothing is trained or fine-tuned; the model simply sees examples of your writing every time it reads a page.

**How accurate is it?** There is no formal benchmark. On the author's own handwriting, each test page was read with that page left out of the examples:
- **Print:** essentially word-perfect.
- **Cursive:** a few words wrong per paragraph, roughly 3 in 60 on the hardest page tested.
- **Mixed cursive and print:** one misread made-up word and one dropped comma.

That is a handful of pages from a single writer. Your results will depend on your handwriting, your photos, and how many samples and corrections you give it. Treat every transcription as a draft to proofread, which is why the app makes you review each page before saving.

## Privacy: where your pages go
- **Nowhere off your machine.** The app's only network connection is to Ollama at `http://localhost:11434`. Ollama runs the model on your computer, and by default it only accepts connections from your own machine. Photos and text are never uploaded. Ollama downloads the model once, at setup.
- **The app runs no server** of its own. It's a desktop window.
- **It keeps copies of corrected pages.** With "Learn from my corrections" on, pages you correct are saved to `data/samples/` (downscaled photo plus text) so they can be used as examples. Everything the app learns lives in `data/`: samples, learned fixes, your formatting note and settings. Delete samples from the Train tab, or delete the folder to start over. `data/` is excluded from git.
- **One way to change this:** if you point `OLLAMA_URL` in `core/engine.py` at another machine, your pages are sent there instead.

## Known limitations
- **Tested only on Windows**, on one machine. The rest is standard Python/Tk, but on macOS and Linux the **Open document** button won't work (it uses a Windows-only call), and nothing else has been verified.
- **One writer at a time.** All samples and corrections are treated as one person's handwriting.
- **Needs a capable machine:** Ollama, a ~6 GB model and, realistically, a GPU.
- **Accuracy is not benchmarked.** See [How accurate is it?](#how-it-reads-handwriting). Expect to proofread cursive.
- **Photos only:** JPG, PNG, WEBP, BMP and TIFF. No iPhone HEIC (export as JPG first) and no PDFs.
- **Formatting is approximate.** It recognises headings, bullets, numbered lists and bold. Underlines, columns, margin notes and drawings are not reproduced.
- **Long examples cost context.** Many examples per page plus long sample pages can exceed the model's context window. The app stops with a clear error rather than giving a silently worse result; lower the number of examples or raise `NUM_CTX`.

## Settings
At the top of `core/engine.py`: `MODEL`, `OLLAMA_URL`, `MAX_SIDE` (the image size sent to the model) and `NUM_CTX` (the context window).

## Project layout
```
app.py                 entry point
core/                  no GUI code; everything here is unit-tested
  engine.py            Ollama calls, prompt building, image prep
  store.py             samples, fixes, style note and settings in data/
  learning.py          word-fix diffing and learning from corrected pages
  pages.py             Page / PageQueue: the photos being transcribed
  docx_out.py          markdown-ish text -> Word document
ui/
  theme.py             pen-and-ink theme: palette, fonts, ttk styles; restyle the app here
  widgets.py           drop zone, image preview, setting-bound inputs
  main_window.py       window, Ollama status bar, background tasks
  transcribe_tab.py    Transcribe tab
  training_tab.py      Train tab
  sample_dialog.py     add/edit sample window
tests/                 pytest suite
assets/                the hand-drawn column: header art, drop zone, empty state, app icon
```

## Tests
```
pip install pytest
pytest              # fast unit tests
pytest -m ollama    # also checks the real model (needs Ollama running)
```

## How this was built
Built with [Claude Code](https://claude.com/claude-code). I designed and directed it, tested it on my own handwriting, and drew the column artwork; Claude wrote most of the code and tests.

## License
[MIT](LICENSE) © 2026 Questing Skills. That covers the code and the column artwork in `assets/`.
