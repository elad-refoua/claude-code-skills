"""check_mixed_order.py - does the add_rtl_paragraph helper in SKILL.md draw MIXED Hebrew + English lines in the
right order in Word?

check_helper_alignment.py measures WHERE a line sits; this measures the ORDER of what is on it, the punctuation
beside English words and numbers, and the spaces.

The model. A mixed line is a row of ISLANDS: a left-to-right stretch (English word, number, date, "p < .001",
an interval with its brackets) inside Hebrew text that flows right to left. Each case below is written as pieces,
H = Hebrew text with ALL its punctuation and spaces, L = one left-to-right island, exactly as a reader expects it.
Expected drawing, left to right on the page: the pieces in reverse order, each H piece reversed character by
character (a run of digits inside H stays readable), each L piece untouched. Brackets are compared by position
only (their glyph is mirrored by the renderer). Spaces count: a space Word drops at a direction boundary fails.

What it does: reads the helper out of SKILL.md itself, builds one paragraph per case, has Word render the .docx
to PDF (hidden, read-only), reads every character's position from the PDF, and compares each line with the
expected drawing. It prints drawn and expected side by side for every case that fails. It then does the same for
a small table built with add_rtl_table (12 cells): each cell's content against the model, and each cell's text
flush with its right grid line.

Usage:  py -X utf8 check_mixed_order.py [--skill PATH\\SKILL.md] [--out DIR] [--tag NAME]
Exit:   0 every case matches | 1 at least one case off | 2 Word or a library is missing
"""
import argparse
import pathlib
import re
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from check_helper_alignment import load_helpers, render  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
HERE = pathlib.Path(__file__).resolve().parent
H, L = "H", "L"

# Each case: (name, [(kind, text), ...]). One line each, short enough not to wrap.
CASES = [
    ("canonical", [(H, "התוכנית משתמשת ב-"), (L, "Zoom"), (H, ", וממשיכה להתפתח.")]),
    ("period-after-english", [(H, "המחקר נערך ב-"), (L, "UCL"), (H, ".")]),
    ("english-in-brackets", [(H, "הפרוטוקול המאוחד ("), (L, "Unified Protocol"), (H, ") נלמד בקורס.")]),
    ("decimal-and-percent", [(H, "שינוי של "), (L, "0.81"), (H, " נקודות בקרב "), (L, "71%"), (H, " מהמשתתפים.")]),
    ("date-with-comma", [(H, "נחתם עם חברת "), (L, "Acme"), (H, " (גרסה "), (L, "2"), (H, ") ביום "),
                         (L, "13/01/2026"), (H, ", והוא בתוקף.")]),
    ("signed-and-interval", [(H, "ההבדל הוא "), (L, "−0.291 [−0.92, 0.33]"), (H, ", בלי מובהקות.")]),
    ("p-value", [(H, "התוצאה מובהקת ("), (L, "p < .001"), (H, ") ובעלת גודל אפקט בינוני.")]),
    ("number-then-period", [(H, "זה זהה לתוצאה מ-"), (L, "9.9"), (H, ".")]),
    ("url-then-period", [(H, "הכתובת: "), (L, "https://example.org/study"), (H, ".")]),
    ("hyphenated-code", [(H, "חולים עם "), (L, "KI-67"), (H, " גבוה ("), (L, "n = 12"), (H, ") נבדקו.")]),
    ("english-first", [(L, "Acme"), (H, " היא חברה ישראלית.")]),
    ("english-last", [(H, "החברה נקראת "), (L, "Acme")]),
    ("slash-date", [(H, "התאריך הוא "), (L, "7/2023"), (H, ".")]),
    ("year-after-prefix", [(H, "פורסם ב-"), (L, "2023"), (H, ".")]),
    ("pure-hebrew-colon", [(H, "מחלות רקע:")]),
    ("list-marker-1", [(H, "2. כותרת")]),
    ("list-marker-2", [(H, "10. כותרת")]),
    ("currency-prefix", [(H, "המחיר הוא "), (L, "₪100"), (H, " לחודש, או "), (L, "$50"), (H, ".")]),
    ("apostrophe", [(H, "מחלת "), (L, "Alzheimer's"), (H, " נפוצה בגיל מבוגר.")]),
    ("thousands-comma", [(H, "נבדקו "), (L, "1,250"), (H, " משתתפים.")]),
    ("email", [(H, "כתבו אל "), (L, "name@example.com"), (H, " בבקשה.")]),
    ("quoted-english", [(H, 'התוכנית "'), (L, "Calm"), (H, '" הופעלה בבית.')]),
    ("two-word-island", [(H, "כלי "), (L, "Microsoft Word"), (H, " פתוח כאן.")]),
    ("range", [(H, "בין "), (L, "3-5"), (H, " פעמים בשבוע.")]),
    ("degree", [(H, "חום של "), (L, "37.5°"), (H, " נמדד.")]),
    ("bracket-first", [(H, "("), (L, "Acme"), (H, ") היא חברה.")]),
    ("negative-first", [(L, "-5"), (H, " הוא מספר שלילי.")]),
    ("maqaf-number", [(H, "יצאו "), (L, "56"), (H, " בדיקות ו־"), (L, "0"), (H, " כשלונות.")]),
    ("number-glued-to-letters", [(H, "הוא נטל "), (L, "10"), (H, 'מ"ג ביום.')]),
    ("citations", [(H, "מחקרים ("), (L, "Smith, 2020; Jones, 2021"), (H, ") תומכים.")]),
    ("percent-negative", [(H, "ירידה של "), (L, "-12%"), (H, ".")]),
]

# A long invented paragraph (it wraps over several lines); checked for Hebrew word order only.
WRAPPED = ("הבדיקה הראשונה נערכה במחלקה ב-Boston ביום 03/05/2025 עם 48 משתתפים (גיל ממוצע 31.5, p < .001). "
           "הציון עלה ב-+4.2 נקודות [2.1, 6.3], וההפרש בין הקבוצות היה \u22120.8 נקודות. "
           "כל הנתונים נשמרו בקובץ results.csv, ואפשר לשחזר אותם בעזרת Python 3.12 בלבד.")

MARKS = "‎‏‪‫‬‭‮⁦⁧⁨⁩"
BRACKETS = str.maketrans({c: "|" for c in "()[]{}<>"})
HEB = re.compile(r"[֐-׿]+")


def logical(case):
    return "".join(t for _k, t in case)


def clean(s):
    """Direction marks dropped, brackets reduced to one symbol, every run of spaces reduced to one, ends trimmed."""
    s = "".join(ch for ch in s if ch not in MARKS).translate(BRACKETS)
    return re.sub(r"\s+", " ", s).strip()


def reverse_h(t):
    """Reverse a Hebrew piece character by character, but keep a digit run readable (a list marker like 10.)."""
    parts = re.split(r"(\d+)", t)
    return "".join(p if p.isdigit() else p[::-1] for p in reversed(parts))


def expected(case):
    return clean("".join(reverse_h(t) if k == H else t for k, t in reversed(case)))


def char_rows(pdf):
    """Every drawn line as a list of (x0, x1, char), in page order, phantom spaces removed."""
    import fitz
    chars = []
    for pno, page in enumerate(fitz.open(str(pdf))):
        for b in page.get_text("rawdict")["blocks"]:
            for ln in b.get("lines", []):
                for s in ln["spans"]:
                    for c in s["chars"]:
                        # a space counts only if it has real width: Word drops the space at some direction
                        # boundaries (the "2.כותרת" bug), and a dropped space must show up as a missing space
                        if c["c"].strip() or (c["bbox"][2] - c["bbox"][0]) > 1.0:
                            chars.append((pno, c["origin"][1], c["bbox"][0], c["c"] if c["c"].strip() else " ",
                                          c["bbox"][2]))
    chars.sort(key=lambda t: (t[0], t[1]))
    rows = []
    for ch in chars:
        if rows and rows[-1][0] == ch[0] and abs(rows[-1][1] - ch[1]) <= 3:
            rows[-1][2].append(ch)
        else:
            rows.append([ch[0], ch[1], [ch]])
    out = []
    for r in rows:
        glyphs = [c for c in r[2] if c[3] != " "]
        keep = []
        for c in r[2]:
            # Word's PDF carries phantom spaces that sit on top of a neighbouring letter; a real space has a gap
            if c[3] == " " and any(min(c[4], g[4]) - max(c[2], g[2]) > 0.6 for g in glyphs):
                continue
            keep.append(c)
        if any(c[3] != " " for c in keep):  # a row of phantom spaces only is not a line
            out.append(sorted(((c[2], c[4], c[3]) for c in keep)))
    return out


def drawn_rows(pdf):
    """One string per drawn line, characters left to right, in page order."""
    return ["".join(ch for _x0, _x1, ch in row) for row in char_rows(pdf)]


# A small table, checked cell by cell: contents, and that every cell's text is flush with its right edge.
TABLE_HEAD = [[(H, "תיאור")], [(H, "כמות")], [(H, 'סה"כ')]]
TABLE_ROWS = [
    [[(H, "ייעוץ ("), (L, "3"), (H, " שעות)")], [(L, "1")], [(L, "1,500.00")]],
    [[(H, "פיתוח "), (L, "Acme")], [(L, "2")], [(L, "1,200.00")]],
    [[(L, "Acme Ltd.")], [(L, "3")], [(L, "-12%")]],
]
CELL_PAD = 5.4  # Word's default cell margin, in points


def build_table(ns, path):
    from docx import Document
    from docx.shared import Pt
    doc = Document()
    doc.styles["Normal"].font.name = "David"
    doc.styles["Normal"].font.size = Pt(12)
    ns["add_rtl_table"](doc, [logical(c) for c in TABLE_HEAD], [[logical(c) for c in r] for r in TABLE_ROWS], size=12)
    doc.save(str(path))
    sec = doc.sections[0]
    return sec.left_margin.pt, sec.right_margin.pt


def column_borders(page):
    """x of every vertical rule on the page, right to left (the table's grid lines)."""
    xs = []
    for d in page.get_drawings():
        for it in d["items"]:
            if it[0] == "l" and abs(it[1].x - it[2].x) < 0.5:
                xs.append(it[1].x)
            elif it[0] == "re" and it[1].width < 1.5:
                xs.append((it[1].x0 + it[1].x1) / 2)
    out = []
    for x in sorted(xs, reverse=True):
        if not out or out[-1] - x > 1.0:
            out.append(x)
    return out


def score_table(pdf, left_m, right_m):
    import fitz
    borders = column_borders(fitz.open(str(pdf))[0])
    if len(borders) != 4:
        return [("(table layout)", False, "found %d vertical grid lines, expected 4" % len(borders), "")]
    rows = char_rows(pdf)
    grid = [TABLE_HEAD] + TABLE_ROWS
    if len(rows) != len(grid):
        return [("(table layout)", False, "%d drawn lines for %d table rows: %s" % (
            len(rows), len(grid), " | ".join(clean("".join(c[2] for c in r)) for r in rows)), "")]
    results = []
    for r, (row, cells) in enumerate(zip(rows, grid)):
        for j, case in enumerate(cells):  # column 0 sits at the right edge
            hi, lo = borders[j], borders[j + 1]  # column 0 is the rightmost one
            mine = [c for c in row if lo <= (c[0] + c[1]) / 2 < hi]
            got = clean("".join(c[2] for c in mine))
            want = expected(case)
            edge = max((c[1] for c in mine if c[2].strip()), default=0)
            flush = abs(edge - (hi - CELL_PAD)) <= 3.0
            name = "table r%dc%d" % (r, j)
            if got == want and flush:
                results.append((name, True, "", ""))
            elif got != want:
                results.append((name, False, got, want))
            else:
                results.append((name, False, "text is %.1f pt from the cell's right edge, expected about %.1f" % (hi - edge, CELL_PAD), ""))
    return results


def wrapped_order(pdf, first_row):
    """Hebrew words of the wrapped paragraph, line by line with the right edge first, against the source."""
    import fitz
    page_words = []
    for pno, page in enumerate(fitz.open(str(pdf))):
        for x0, y0, x1, y1, w, *_ in page.get_text("words"):
            page_words.append((pno, (y0 + y1) / 2, x1, w))
    page_words.sort(key=lambda t: (t[0], t[1]))
    rows = []
    for w in page_words:
        if rows and rows[-1][0] == w[0] and abs(rows[-1][1] - w[1]) <= 4:
            rows[-1][2].append(w)
        else:
            rows.append([w[0], w[1], [w]])
    vis = []
    for r in rows[first_row:]:
        for w in sorted(r[2], key=lambda w: -w[2]):
            vis.extend(HEB.findall(w[3]))
    want = HEB.findall(WRAPPED)
    if vis == want:
        return True, "Hebrew word order matches the source (%d words)" % len(want)
    i = next((k for k, (a, b) in enumerate(zip(vis, want)) if a != b), min(len(vis), len(want)))
    return False, "Hebrew word order differs at word %d: drawn %r, source %r" % (
        i + 1, vis[i] if i < len(vis) else None, want[i] if i < len(want) else None)


def build(emit, path):
    from docx import Document
    from docx.shared import Pt
    doc = Document()
    doc.styles["Normal"].font.name = "David"
    doc.styles["Normal"].font.size = Pt(12)
    for _name, case in CASES:
        emit(doc, logical(case))
    emit(doc, WRAPPED)
    doc.save(str(path))


def score(pdf):
    rows = drawn_rows(pdf)
    results = []
    n = len(CASES)
    if len(rows) < n:
        return [("(layout)", False, "only %d drawn lines for %d cases" % (len(rows), n), "")], rows
    for (name, case), row in zip(CASES, rows):
        got, want = clean(row), expected(case)
        results.append((name, got == want, got, want))
    ok, note = wrapped_order(pdf, n)
    results.append(("wrapped", ok, note, ""))
    return results, rows


def report(results, label):
    bad = 0
    print("== %s" % label)
    for name, ok, got, want in results:
        if ok:
            print("   PASS  %-22s %s" % (name, got if name.startswith("wrapped") else ""))
        else:
            bad += 1
            if want:
                print("   FAIL  %-22s drawn    %s\n         %-22s expected %s" % (name, got, "", want))
            else:
                print("   FAIL  %-22s %s" % (name, got))
    print("   %d of %d cases match" % (len(results) - bad, len(results)))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", default=str(HERE.parent / "SKILL.md"))
    ap.add_argument("--out", default=str(pathlib.Path(tempfile.gettempdir()) / "hebrew-docx-check"))
    ap.add_argument("--tag", default="mixed")
    a = ap.parse_args()
    try:
        import docx, fitz  # noqa: F401
    except ImportError as e:
        print("MISSING LIBRARY:", e)
        return 2
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    print("helper read from:", a.skill)
    ns = load_helpers(a.skill)
    docx_p, pdf_p = out / ("%s.docx" % a.tag), out / ("%s.pdf" % a.tag)
    build(lambda doc, text: ns["add_rtl_paragraph"](doc, text), docx_p)
    try:
        info = render(docx_p, pdf_p)
    except RuntimeError as e:
        print(e)
        return 2
    results, _rows = score(pdf_p)
    bad = report(results, "Word rendered %s (%s)" % (pdf_p.name, info))
    tdocx, tpdf = out / ("%s_table.docx" % a.tag), out / ("%s_table.pdf" % a.tag)
    lm, rm = build_table(ns, tdocx)
    try:
        info = render(tdocx, tpdf)
    except RuntimeError as e:
        print(e)
        return 2
    bad += report(score_table(tpdf, lm, rm), "Word rendered %s (%s)" % (tpdf.name, info))
    print("RESULT:", "PASS" if bad == 0 else "FAIL (%d case(s) off)" % bad)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
