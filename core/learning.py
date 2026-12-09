"""How the app learns from corrections.

- Word fixes: diff the model's text against the user's corrected text and record short
  misreadings ("clam" -> "claim"). A fix seen AUTO_FIX_MIN_COUNT times is applied automatically.
- Samples: the most-corrected pages (top N%) are kept as new handwriting samples.
"""

import difflib
import math
import re
from dataclasses import dataclass

AUTO_FIX_MIN_COUNT = 2      # a misreading seen this many times is fixed automatically
MAX_FIX_WORDS = 3           # only learn fixes for short phrases, not whole rewritten sentences

WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'&/\-]*")


def find_word_fixes(model_text, final_text):
    """Return [(wrong, right)] word/phrase replacements between the two texts."""
    a = WORD_RE.findall(model_text)
    b = WORD_RE.findall(final_text)
    sm = difflib.SequenceMatcher(a=[w.lower() for w in a], b=[w.lower() for w in b], autojunk=False)
    fixes = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "replace":
            continue
        wrong, right = a[i1:i2], b[j1:j2]
        if len(wrong) == len(right) and len(wrong) > 1:
            pairs = list(zip(wrong, right))   # several separate misread words
        elif len(wrong) <= MAX_FIX_WORDS and len(right) <= MAX_FIX_WORDS:
            pairs = [(" ".join(wrong), " ".join(right))]
        else:
            continue
        fixes += [(w, r) for w, r in pairs if w.lower() != r.lower()]
    return fixes


def apply_fixes(text, fixes):
    """Whole-word, case-preserving replacement of each (wrong, right) pair."""
    for wrong, right in sorted(fixes, key=lambda f: -len(f[0])):
        pattern = re.compile(r"(?<![\w'])" + re.escape(wrong).replace(r"\ ", r"\s+") + r"(?![\w'])",
                             re.IGNORECASE)
        text = pattern.sub(lambda m, r=right: _match_case(m.group(0), r), text)
    return text


def _match_case(original, replacement):
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    if original[:1].isupper() and not replacement[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


@dataclass
class LearnResult:
    samples_added: int = 0
    fixes_learned: int = 0


def learn_from_pages(store, pages, keep_percent):
    """Learn from the user's corrections on `pages` (core.pages.Page objects).

    Word fixes are learned from every corrected page (they cost nothing). Only the top
    `keep_percent`% most-corrected pages become new samples. Re-saving the same correction
    learns nothing new; editing a page that is already a sample updates that sample.
    """
    result = LearnResult()
    candidates = []
    for page in pages:
        if not page.edited:
            continue
        if page.learned_text is not None and page.learned_text.strip() == page.text.strip():
            continue
        if page.learned_text is None:   # fixes are counted once per transcription
            fixes = find_word_fixes(page.model_text, page.text)
            store.record_fixes(fixes)
            result.fixes_learned += len(fixes)
        page.learned_text = page.text
        if page.sample_id and store.get_sample(page.sample_id):
            store.update_sample(page.sample_id, text=page.text)
        else:
            similarity = difflib.SequenceMatcher(None, page.model_text, page.text).ratio()
            candidates.append((similarity, page))

    keep = math.ceil(len(candidates) * keep_percent / 100) if keep_percent > 0 else 0
    candidates.sort(key=lambda c: c[0])   # least similar = most corrected = most to learn from
    for _, page in candidates[:keep]:
        try:
            page.sample_id = store.add_sample(page.path, page.text, source="correction")
            result.samples_added += 1
        except OSError:
            continue
    return result
