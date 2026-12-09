"""Talks to the local Ollama server: image prep, prompt building, transcription."""

import base64
import io
import json
import re
import urllib.error
import urllib.request

from PIL import Image, ImageOps

from .learning import apply_fixes as _apply_fixes

# ---------------- config ----------------
OLLAMA_URL = "http://localhost:11434"
MODEL = "qwen3-vl:8b-instruct"
MAX_SIDE = 1600          # longest side of the page image sent to the model (px)
NUM_CTX = 24576          # context window: ~1,100 tokens per example image + its text, plus the page
TIMEOUT = 300            # seconds per request
# ----------------------------------------

SYSTEM_PROMPT = """You transcribe photos of handwritten notes. All pages are written by the same person.

This writer uses two handwriting styles, cursive and print, and switches between them freely,
even within a single line or word. Read each word in whichever style it is written. Do not let
a switch in style change how you read the words around it. The example pages show both styles.

Rules:
- Transcribe exactly what is written, word for word. Do not fix spelling, summarize, translate or add anything.
- Output only the transcription. No preamble, no commentary, no code fences.
- If a word cannot be read, write [illegible]. Leave out text that is crossed out.
- Lines that simply wrap at the edge of the page belong to the same paragraph: join them.
- Keep the writer's structure using light markdown:
  - "# " for a title or heading (use "## " for a smaller sub-heading)
  - "- " for bulleted or dashed items (indent nested items by two spaces)
  - "1. " for numbered items, keeping the writer's own numbers
  - "**text**" for words the writer boxed or circled (ignore underlining)
  - a blank line between paragraphs and sections"""

USER_PROMPT = "Transcribe this handwritten page."


class OllamaError(Exception):
    pass


def prepare_image(path, max_side=MAX_SIDE):
    """Open, fix phone rotation, downscale, return base64 JPEG."""
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _request(path, payload=None, timeout=TIMEOUT):
    url = OLLAMA_URL.rstrip("/") + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            body = json.loads(body).get("error", body)
        except json.JSONDecodeError:
            pass
        raise OllamaError(f"Ollama error {e.code}: {body}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise OllamaError(f"Can't reach Ollama at {OLLAMA_URL} ({getattr(e, 'reason', e)}). "
                          "Is Ollama running?") from None


def check_ollama():
    """Returns (ok, message)."""
    try:
        tags = _request("/api/tags", timeout=5)
    except OllamaError as e:
        return False, str(e)
    names = {m.get("name") for m in tags.get("models", [])}
    if MODEL in names or f"{MODEL}:latest" in names:
        return True, f"Ollama OK · model {MODEL}"
    return False, f"Ollama is running but model '{MODEL}' is missing. Run: ollama pull {MODEL}"


def build_system_prompt(store):
    parts = [SYSTEM_PROMPT]
    if store.style:
        parts.append("How this writer formats their notes (follow it):\n" + store.style)
    fixes = store.top_fixes()
    if fixes:
        lines = "\n".join(f'- "{w}" is actually "{r}"' for w, r, _ in fixes)
        parts.append("This writer's handwriting has been misread before. Known misreadings to avoid:\n" + lines)
    return "\n\n".join(parts)


def build_messages(image_b64, store, num_examples=None, exclude_id=None):
    k = store.settings["num_examples"] if num_examples is None else num_examples
    messages = [{"role": "system", "content": build_system_prompt(store)}]
    for ex_img, ex_text, ex_style in store.pick_examples(k, exclude_id=exclude_id):
        hint = {"cursive": " (example written in cursive)",
                "print": " (example written in print)",
                "mixed": " (example mixing cursive and print)"}.get(ex_style, "")
        messages.append({"role": "user", "content": USER_PROMPT + hint, "images": [ex_img]})
        messages.append({"role": "assistant", "content": ex_text})
    messages.append({"role": "user", "content": USER_PROMPT, "images": [image_b64]})
    return messages


def clean_output(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    text = text.strip()
    fence = re.match(r"^```[\w-]*\n(.*?)\n?```$", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1)
    return text.strip()


def chat(messages):
    resp = _request("/api/chat", {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "keep_alive": "15m",
        "options": {"temperature": 0, "num_ctx": NUM_CTX},
    })
    # If the prompt filled the window, Ollama silently cut its start (the instructions/examples).
    if resp.get("prompt_eval_count", 0) >= NUM_CTX - 256:
        raise OllamaError("Too many examples for the model's context window. Lower 'Examples sent "
                          "per page' on the Train tab, or raise NUM_CTX in engine.py.")
    return resp.get("message", {}).get("content", "")


AMPERSAND_RE = re.compile(r"(?<!\S)&(?!\S)")   # a standalone "&" only, so "R&D" and "AT&T" stay as written


def transcribe(path, store, exclude_id=None, apply_fixes=True):
    """Transcribe one image file. Returns the model text after automatic clean-ups and word fixes."""
    messages = build_messages(prepare_image(path), store, exclude_id=exclude_id)
    text = clean_output(chat(messages))
    if store.settings.get("ampersand_to_and", True):
        text = AMPERSAND_RE.sub("and", text)
    return _apply_fixes(text, store.auto_fixes()) if apply_fixes else text


def suggest_style(store):
    """Ask the model to describe the writer's formatting habits from saved sample texts."""
    texts = [s["text"] for s in store.samples if s["text"]][-12:]
    if not texts:
        raise OllamaError("Add a few handwriting samples first.")
    joined = "\n\n=====\n\n".join(t[:1500] for t in texts)
    prompt = (
        "Below are transcriptions of one person's handwritten notes, separated by =====.\n"
        "Describe this writer's formatting habits in 3-8 short bullet points, as instructions for "
        "someone transcribing their future notes: how they mark headings, lists and emphasis, "
        "abbreviations and symbols they use, how they write dates, etc. Only include habits you can "
        "actually see. Output only the bullet points.\n\n" + joined
    )
    return clean_output(chat([{"role": "user", "content": prompt}]))
