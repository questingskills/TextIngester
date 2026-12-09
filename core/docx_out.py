"""Turn transcribed pages (light markdown) into a Word document."""

import os
import re

from docx import Document
from docx.shared import Pt, RGBColor, Inches

HEADING_RE = re.compile(r"^(#{1,3})\s+(.*)$")
# Dashes and arrows both mark bullets. Dashes need a following space (so "-5 degrees" stays text).
BULLET_RE = re.compile(r"^(\s*)(?:->|[→⇒➔➜])\s*(.*)$|^(\s*)[-*•–]\s+(.*)$")
NUMBER_RE = re.compile(r"^(\s*)(\d+[.)])\s+(.*)$")
CHECK_RE = re.compile(r"^\[( |x|X)\]\s*")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


def _add_inline(paragraph, text):
    """Add text to a paragraph, honouring **bold**."""
    pos = 0
    for m in BOLD_RE.finditer(text):
        if m.start() > pos:
            paragraph.add_run(text[pos:m.start()])
        paragraph.add_run(m.group(1)).bold = True
        pos = m.end()
    if pos < len(text):
        paragraph.add_run(text[pos:])


def _checkbox(text):
    m = CHECK_RE.match(text)
    if not m:
        return text
    return ("☑ " if m.group(1).lower() == "x" else "☐ ") + text[m.end():]


def _write_page(doc, text):
    plain = []  # consecutive plain lines -> one paragraph with line breaks

    def flush():
        if plain:
            p = doc.add_paragraph()
            for i, line in enumerate(plain):
                if i:
                    p.add_run().add_break()
                _add_inline(p, line)
            plain.clear()

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            flush()
            continue
        if m := HEADING_RE.match(line):
            flush()
            doc.add_heading(m.group(2).replace("**", ""), level=len(m.group(1)))
        elif m := BULLET_RE.match(line):
            flush()
            indent, item = (m.group(1), m.group(2)) if m.group(2) is not None else (m.group(3), m.group(4))
            nested = len(indent.expandtabs(4)) >= 2
            p = doc.add_paragraph(style="List Bullet 2" if nested else "List Bullet")
            _add_inline(p, _checkbox(item))
        elif m := NUMBER_RE.match(line):
            flush()
            # Keep the writer's own numbers (Word's auto-numbering would renumber across lists).
            p = doc.add_paragraph()
            indent = 0.5 if len(m.group(1).expandtabs(4)) >= 2 else 0.25
            p.paragraph_format.left_indent = Inches(indent + 0.25)
            p.paragraph_format.first_line_indent = Inches(-0.25)
            p.paragraph_format.space_after = Pt(2)
            _add_inline(p, f"{m.group(2)}\t{_checkbox(m.group(3))}")
        else:
            plain.append(_checkbox(line.strip()))
    flush()


def build_docx(pages, out_path, include_filenames=False):
    """pages: list of (source_path, text, error_or_None)."""
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)

    for i, (src, text, error) in enumerate(pages):
        if i:
            doc.add_page_break()
        if include_filenames:
            cap = doc.add_paragraph()
            run = cap.add_run(os.path.basename(src))
            run.italic = True
            run.font.size = Pt(8)
            run.font.color.rgb = RGBColor(0x88, 0x88, 0x88)
        if error:
            p = doc.add_paragraph()
            run = p.add_run(f"[Could not transcribe {os.path.basename(src)}: {error}]")
            run.italic = True
            run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
        else:
            _write_page(doc, text)

    doc.save(out_path)
    return out_path
