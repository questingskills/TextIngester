# TextIngester

Drag in photos of handwriting and get a Word document. It runs entirely on your machine through [Ollama](https://ollama.com) and learns your handwriting as you use it.

## Setup
```
pip install -r requirements.txt
ollama pull qwen3-vl:8b-instruct   # skip if you already have it
```
Make sure Ollama is running, then double-click `run.bat` (or run `python app.py`).

## Use
1. **Transcribe tab:** drop photos (or a folder) on the drop zone. Reorder them with Up/Down, since the list order is the page order in the document. Click **Transcribe new pages**.
2. Click a page to check the text next to the photo, and fix any mistakes.
3. Click **Save to Word…**. You get one `.docx`, with a page break between photos. Headings, bullets (dashes or arrows) and numbered lists come out as real Word formatting.

## Teaching it your handwriting (Train tab)
- **Samples:** add a few photos of your writing with the correct text. **Auto-draft** fills in the model's reading so you only have to fix it. Every page is read with a few samples shown to the model as examples. Pinned (★) samples are used first, then the newest. You set how many with "Examples sent per page".
- **Cursive and print:** tag each sample as Cursive, Print or Both/mixed. Each page is sent with at least one cursive and one print example whenever you have them, and the model is told that you switch between the two freely. The Train tab warns you when one of the styles has no samples. Short crops of a few lines are good samples and are faster than whole pages.
- **Corrections:** when "Learn from my corrections" is on, every word you change is recorded as a learned fix, which costs nothing. A fix you've made twice is applied automatically from then on. "Keep N% of corrected pages as samples" decides how many edited pages are also saved as samples, most-corrected first. Corrected pages are added as "mixed"; you can retag them with Edit.
- **Formatting note:** describe how you lay out your notes, or click **Suggest from samples**. The note goes into every prompt.

**Speed:** the time per page depends on *Examples sent per page*, not on how many samples you've saved. The status line shows seconds per page so you can tune it.

Everything the app learns is stored in `data/` (ignored by git, so it never leaves your machine). Back up that folder to keep it.

## Settings
At the top of `core/engine.py`: `MODEL`, `OLLAMA_URL`, `MAX_SIDE` (the image size sent to the model) and `NUM_CTX` (the context window). If you get a "too many examples" error, raise `NUM_CTX` or lower the number of examples.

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
