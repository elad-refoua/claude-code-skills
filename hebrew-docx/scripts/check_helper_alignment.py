"""check_helper_alignment.py - does the add_rtl_paragraph helper in SKILL.md put Hebrew on the RIGHT in Word?

Why it exists: in a bidi paragraph w:jc is logical ("right" = the END of the line = the visual left), so
`p.alignment = RIGHT` on a Hebrew paragraph left-aligns it. A check of word order does not notice; this one
measures position.

What it does: reads the helper code out of SKILL.md itself (never a copy), builds one page per case, lets Word
render the .docx to PDF (ExportAsFixedFormat, hidden, read-only), and measures where the text sits on each page.
Two layouts: a plain document, and one with set_section_rtl (page-level bidi, also printed in SKILL.md).

PASS needs: on every RTL page, the right edge of EVERY line is on the right margin; on the English page, the
left edge is on the left margin. It names the PDF it read and prints the numbers it measured. It also prints, as
INFO only (never part of PASS/FAIL), whether the Hebrew words read in the source order; the real check for order,
punctuation and spaces is check_mixed_order.py in this folder.

Usage:  py -X utf8 check_helper_alignment.py [--skill PATH\\SKILL.md] [--out DIR] [--tag NAME]
Exit:   0 all pages where they should be | 1 at least one page off | 2 Word or a library is missing
"""
import argparse
import collections
import pathlib
import re
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")

HERE = pathlib.Path(__file__).resolve().parent
RENDER = HERE / "render_to_pdf.ps1"
TOL = 2.0  # points

# (name, kind, text) - one page each. "rtl" pages must hug the right margin, "ltr" the left one.
CASES = [
    ("heading", "rtl", "חוזה שירותים"),
    ("short", "rtl", "ההסכם נחתם בין הצדדים."),
    ("wrapped", "rtl",
     'ההסכם נחתם בין חברת Acme בע"מ לבין הלקוח (גרסה 2) ביום 13/01/2026, והוא כולל שלושה נספחים: '
     "נספח תשלומים, נספח אבטחת מידע ונספח סודיות. כל צד מתחייב לפעול בתום לב ובהתאם להוראות הדין, "
     "ולהודיע לצד השני על כל שינוי מהותי בנסיבות, תוך שבעה ימים מיום שנודע לו עליו."),
    ("label", "rtl", "מחלות רקע:"),
    ("english", "ltr", "This line is English only, so it should sit at the left edge."),
]


def code_blocks(skill_text):
    return re.findall(r"```python\n(.*?)```", skill_text, flags=re.S)


def load_helpers(skill_path):
    text = pathlib.Path(skill_path).read_text(encoding="utf-8")
    blocks = code_blocks(text)
    helper = next(b for b in blocks if "def add_rtl_paragraph" in b).split("\ndoc = Document()")[0]
    section = next(b for b in blocks if "def set_section_rtl" in b).split("\n# A letterhead")[0]
    table = next(b for b in blocks if "def set_cell_rtl_text" in b).split("\n# Logical column order")[0]
    ns = {}
    exec(compile(helper, "SKILL.md:add_rtl_paragraph", "exec"), ns)
    exec(compile(section, "SKILL.md:set_section_rtl", "exec"), ns)
    exec(compile(table, "SKILL.md:add_rtl_table", "exec"), ns)
    return ns


def build(ns, with_section, path):
    doc = ns["Document"]()
    doc.styles["Normal"].font.name = "David"
    doc.styles["Normal"].font.size = ns["Pt"](12)
    if with_section:
        ns["set_section_rtl"](doc)
    for i, (name, _kind, text) in enumerate(CASES):
        ns["add_rtl_paragraph"](doc, text, heading_level=1 if name == "heading" else None)
        if i < len(CASES) - 1:
            doc.add_page_break()
    doc.save(str(path))
    sec = doc.sections[0]
    return sec.left_margin.pt, sec.right_margin.pt


def render(docx, pdf):
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(RENDER),
           "-Docx", str(docx), "-Pdf", str(pdf)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", creationflags=0x08000000)
    if r.returncode != 0 or not pathlib.Path(pdf).exists():
        raise RuntimeError("Word did not render %s: %s" % (docx, (r.stdout + r.stderr).strip()[:300]))
    return r.stdout.strip()


HEB = re.compile(r"[֐-׿]+")


def hebrew_order_note(page, text):
    """INFORMATIONAL, not part of PASS/FAIL: Hebrew words in visual right-to-left order (line by line, right edge
    first) against the logical order. Alignment is position, this is reading order; they fail separately."""
    lines = collections.defaultdict(list)
    for x0, y0, x1, y1, w, *_ in page.get_text("words"):
        lines[round(y1 / 3)].append((x1, w))
    vis = [t for k in sorted(lines) for _x, w in sorted(lines[k], reverse=True) for t in HEB.findall(w)]
    want = HEB.findall(text)
    if vis == want:
        return "Hebrew word order matches the source (%d words)" % len(want)
    diff = next(((a, b) for a, b in zip(vis, want) if a != b), (None, None))
    return "Hebrew word order DIFFERS from the source: word %d is %r, source has %r" % (
        next(i for i, (a, b) in enumerate(zip(vis, want)) if a != b) + 1 if diff[0] else 0, diff[0], diff[1])


def measure(pdf, left_m, right_m):
    import fitz
    d = fitz.open(str(pdf))
    out = []
    for (name, kind, _t), page in zip(CASES, d):
        lines = collections.defaultdict(list)
        for x0, y0, x1, y1, w, *_ in page.get_text("words"):
            lines[round(y1 / 3)].append((x0, x1))
        rights = [max(x1 for _a, x1 in v) for v in lines.values()]
        lefts = [min(x0 for x0, _b in v) for v in lines.values()]
        right_edge, left_edge = page.rect.width - right_m, left_m
        if kind == "rtl":
            off = max(abs(r - right_edge) for r in rights)
            ok = off <= TOL
            note = "right edges %.1f..%.1f vs margin %.1f over %d line(s)" % (min(rights), max(rights), right_edge, len(rights))
        else:
            off = max(abs(l - left_edge) for l in lefts)
            ok = off <= TOL
            note = "left edges %.1f..%.1f vs margin %.1f over %d line(s)" % (min(lefts), max(lefts), left_edge, len(lefts))
        out.append((name, kind, ok, note, hebrew_order_note(page, _t) if kind == "rtl" else ""))
    return d, out


def sheet(d, path):
    from PIL import Image
    ims = []
    for page in d:
        pm = page.get_pixmap(matrix=__import__("fitz").Matrix(0.45, 0.45))
        ims.append(Image.frombytes("RGB", (pm.width, pm.height), pm.samples))
    w, h = ims[0].size
    sh = Image.new("RGB", (w * len(ims) + 8 * (len(ims) - 1), h), "white")
    for i, im in enumerate(ims):
        sh.paste(im, (i * (w + 8), 0))
    sh.save(str(path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", default=str(HERE.parent / "SKILL.md"))
    ap.add_argument("--out", default=str(pathlib.Path(tempfile.gettempdir()) / "hebrew-docx-check"))
    ap.add_argument("--tag", default="run")
    a = ap.parse_args()
    try:
        import docx, fitz, PIL  # noqa: F401
    except ImportError as e:
        print("MISSING LIBRARY:", e)
        return 2
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    print("helper read from:", a.skill)
    ns = load_helpers(a.skill)
    bad = 0
    for layout, with_section in (("plain", False), ("section_rtl", True)):
        docx_p, pdf_p = out / ("%s_%s.docx" % (a.tag, layout)), out / ("%s_%s.pdf" % (a.tag, layout))
        left_m, right_m = build(ns, with_section, docx_p)
        try:
            info = render(docx_p, pdf_p)
        except RuntimeError as e:
            print(e)
            return 2
        d, res = measure(pdf_p, left_m, right_m)
        sheet(d, out / ("%s_%s.png" % (a.tag, layout)))
        print("-- layout %s: Word rendered %s (%s) margins L%.1f R%.1f pt" % (layout, pdf_p.name, info, left_m, right_m))
        for name, kind, ok, note, order in res:
            print("   %-8s %s  %s  %s" % (name, kind, "PASS" if ok else "FAIL", note))
            if order:
                print("            INFO  %s" % order)
            bad += 0 if ok else 1
    print("RESULT:", "PASS" if bad == 0 else "FAIL (%d page(s) off)" % bad)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
