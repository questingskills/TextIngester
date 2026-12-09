from docx import Document

from core.docx_out import build_docx


def paragraphs(path):
    return [(p.style.name, p.text) for p in Document(path).paragraphs if p.text]


def test_markdown_becomes_word_structure(tmp_path):
    text = ("# Title\n## Sub\nfirst line\nwrapped line\n\n- dash\n→ arrow\n-> ascii arrow\n"
            "  - nested\n1. one\n2. **two**\n[x] done\n\n-5 degrees outside")
    out = tmp_path / "t.docx"
    build_docx([("page.png", text, None)], str(out))
    assert paragraphs(out) == [
        ("Heading 1", "Title"),
        ("Heading 2", "Sub"),
        ("Normal", "first line\nwrapped line"),
        ("List Bullet", "dash"),
        ("List Bullet", "arrow"),
        ("List Bullet", "ascii arrow"),
        ("List Bullet 2", "nested"),
        ("Normal", "1.\tone"),
        ("Normal", "2.\ttwo"),
        ("Normal", "☑ done"),
        ("Normal", "-5 degrees outside"),
    ]
    bold = [r.text for p in Document(out).paragraphs for r in p.runs if r.bold]
    assert bold == ["two"]


def test_pages_errors_and_filenames(tmp_path):
    out = tmp_path / "t.docx"
    build_docx([("a.png", "hello", None), ("b.png", "", "boom")], str(out), include_filenames=True)
    texts = [t for _, t in paragraphs(out)]
    assert texts == ["a.png", "hello", "b.png", "[Could not transcribe b.png: boom]"]
    breaks = sum('w:br w:type="page"' in p._p.xml for p in Document(out).paragraphs)
    assert breaks == 1
