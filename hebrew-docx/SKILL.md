---
name: hebrew-docx
description: "Create Hebrew/RTL Word (.docx) files with python-docx that render correctly in Word: RTL paragraphs, English and numbers inside Hebrew lines, tables, templates. Ships checks that render in Word."
---

# Hebrew Word documents (RTL) with python-docx

Hebrew in Word breaks in a few specific, repeatable ways: the whole paragraph sits at the left margin, an English word
swaps places with the Hebrew around it, the comma after a date lands on the wrong side, a table reads backwards. This
skill is the set of rules and the code that avoid them, **measured by having Word itself render the output** (Word 16,
David 12 pt) and reading the position of every character back from the PDF. LibreOffice, macOS Preview and most
viewers are forgiving and hide these bugs, so a Hebrew .docx is checked in Word or it is not checked.

## The four rules

1. **Every Hebrew paragraph carries `<w:bidi/>` and NO alignment.** `w:jc` is logical, not physical: "right" means the
   END of the line, and the end of a bidi line is the visual LEFT. So `paragraph.alignment = RIGHT`, or a `w:jc` of
   `right`, on a Hebrew paragraph pushes it to the left margin. A bidi paragraph with no `w:jc` starts at its start edge,
   the visual right. A line with no Hebrew at all (a lab value, a drug name, an English-only row) is an ordinary LTR
   paragraph, left-aligned. Measured: with `RIGHT`, every Hebrew test page sat at the left margin; without it, every
   line ended on the right margin (within 0.3 pt), in a plain document and in one with page-level `w:bidi`.

2. **Split every Hebrew line into ISLANDS, flag `<w:rtl/>` on every run that is NOT an island, and never on an island.**
   An island is a left-to-right stretch inside the Hebrew text: an English word or phrase, a number, a date,
   `p < .001`, an interval with its brackets. Word gives a space, comma, period, bracket or hyphen the direction of the
   RUN it sits in, not of the paragraph. So the Hebrew AND the spaces and punctuation around each island go in
   rtl-flagged runs, and each island goes in its own unflagged run, with none of its edge punctuation. Measured in Word
   on 32 mixed lines (`scripts/check_mixed_order.py`), lines drawn exactly as a reader expects:

   | How the runs are written | Lines right, of 32 |
   |---|---|
   | islands, `w:rtl` on every non-island run (this skill) | **32** |
   | the same plus Unicode direction marks around each island | 32 (the marks add nothing) |
   | `w:rtl` on every run, islands too, or one `w:rtl` run per paragraph | 27 (`13/01/2026` drawn as `2026/01/13`, `7/2023` as `2023/7`, intervals reversed) |
   | `w:rtl` on the Hebrew runs, punctuation left stuck to the island | 17 (a `)` after a number and a `,` after a date on the wrong side) |
   | no `w:rtl` on any run, relying on `<w:bidi/>` alone | 10 when only mixed paragraphs omit it; 0 when every run omits it (Word draws the line left to right) |

3. **What is in an island and what is not.** In: a sign right before a digit (`-5`, but not the prefix hyphen of `ב-5`),
   a currency symbol right before a digit (`₪100`), a percent or degree sign right after one, and a closing bracket whose
   opening bracket is inside the island (`[-0.92, 0.33]`). Two English or number stretches with only spaces and
   punctuation between them are ONE island (`Smith, 2020; Jones, 2021`, `Microsoft Word`). Out: a list marker at the
   start of the line (`2.`, `10.`) is Hebrew text, so its period does not flip to `.2`, and every space, comma, period,
   quote and bracket that touches an island from outside. A date such as `13/01/2026` or `7/2023` is an island, in its
   own unflagged run.

4. **Every run sets the complex-script font and size.** Hebrew is a "complex script" in Word's model, so `w:ascii` and
   `w:sz` alone never govern the Hebrew glyphs: also set `w:cs` and `w:szCs`. Bold and italic are the same: `w:b` and
   `w:i` only affect Latin, so add `w:bCs` and `w:iCs`. **Do not insert Unicode direction marks or isolates (LRM, RLM,
   LRE..PDF, FSI/PDI) to force order.** In an earlier Word test the isolates were drawn as visible dotted boxes in
   David, Arial, Times New Roman and Calibri, and RLM swallowed a space and detached a period; with the island split, LRM
   and RLM change nothing (32 of 32 lines with and without them).

## Do not copy these (they circulate, and an earlier version of this skill had two of them)

- `w:jc` right or `paragraph.alignment = RIGHT` on Hebrew paragraphs: left-aligns them (rule 1).
- `w:rtl` on every run, or a single `w:rtl` run for a whole paragraph: reverses dates and intervals (rule 2).
- Relying on `<w:bidi/>` alone with no `w:rtl` anywhere (rule 2).
- `get_display()` from python-bidi on text that goes into a .docx: that is the PDF path. Word applies the bidi algorithm
  itself, so pre-shaping the string reverses it twice.

## Paragraphs

`add_rtl_paragraph` chooses the base direction per paragraph (any Hebrew letter: RTL; none: LTR), splits the line into
islands and the rest, and writes every run with the complex-script font and size. It covers body paragraphs; headers,
footers and list paragraphs are other parts of the file, so run the same split over each of their paragraphs.

```python
import re
from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

# Hebrew block + Hebrew presentation forms.
_HEB = re.compile(r'[\u0590-\u05FF\uFB1D-\uFB4F]')
_LIST_MARKER = re.compile(r'\d{1,2}')     # a 1-2 digit list marker such as "2." or "10."
_SIGNS = '+-\u2212'                       # a sign right before a digit belongs to the number
_CURRENCY = '$\u20aa\u20ac\u00a3\u00a5'   # so does a currency symbol
_AFTER = '%\u00b0\u2030'                  # a percent or degree sign right after a digit
_PAIR = {'(': ')', '[': ']', '{': '}'}

def _is_ltr(ch):
    """Strong left-to-right character: an ASCII letter or digit."""
    return ch.isascii() and ch.isalnum()

def _islands(text):
    """(start, end) ranges of the left-to-right ISLANDS in a line of Hebrew text.

    An island runs from one strong left-to-right character (ASCII letter or digit) to the last one that
    is joined to it by neutral characters only, so "p < .001", "13/01/2026", "Microsoft Word" and
    "[-0.92, 0.33]" are one island each. It also takes a sign or currency symbol right before its first
    digit, a percent or degree sign right after its last digit, and the closing bracket of any bracket it
    opens. Everything else, the Hebrew and the spaces and punctuation around an island, is NOT in it:
    Word gives a neutral character the direction of the run it sits in, so an island's edge punctuation
    must stay in the Hebrew run beside it (measured: scripts/check_mixed_order.py).
    """
    n = len(text)
    idx = [i for i, ch in enumerate(text) if _is_ltr(ch)]
    if not idx:
        return []
    groups = [[idx[0]]]
    for a, b in zip(idx, idx[1:]):
        if _HEB.search(text[a + 1:b]):
            groups.append([b])
        else:
            groups[-1].append(b)
    out = []
    for g in groups:
        s, e = g[0], g[-1] + 1
        if s > 0 and text[s].isdigit():
            if text[s - 1] in _SIGNS and (s < 2 or not _HEB.match(text[s - 2])):
                s -= 1  # "-5", but not the prefix hyphen of "ב-5"
            elif text[s - 1] in _CURRENCY:
                s -= 1
        if e < n and text[e] in _AFTER:
            e += 1
        stack = []
        for ch in text[s:e]:
            if ch in _PAIR:
                stack.append(ch)
            elif stack and ch == _PAIR[stack[-1]]:
                stack.pop()
        while stack and e < n and text[e] == _PAIR[stack[-1]]:
            stack.pop()
            e += 1
        out.append((s, e))
    # a list marker at the very start ("2." or "10.") is part of the Hebrew text, not an island
    if (out and out[0][0] == 0 and _LIST_MARKER.fullmatch(text[:out[0][1]])
            and text[out[0][1]:out[0][1] + 1] == '.'):
        out = out[1:]
    return out

def _split_by_script(text):
    """Split a line into (segment, is_rtl) runs. Each island is one run with is_rtl False; everything
    between islands (the Hebrew, and the spaces and punctuation around each island) is one run with
    is_rtl True. A line with no Hebrew at all is one run with is_rtl False."""
    if not _HEB.search(text):
        return [(text, False)] if text else []
    segs, pos = [], 0
    for s, e in _islands(text):
        if s > pos:
            segs.append((text[pos:s], True))
        segs.append((text[s:e], False))
        pos = e
    if pos < len(text):
        segs.append((text[pos:], True))
    return segs

def _para_is_rtl(text):
    """Choose the paragraph base direction for a Hebrew document.

    Any Hebrew letter -> RTL base: a Hebrew sentence routinely embeds English
    terms, drug names, or numbers and must still flow right-to-left. No Hebrew
    but Latin present -> LTR base, so a pure-English line (a lab value, an
    English-only clinical row) renders left-aligned instead of hugging the right
    margin. All-neutral (digits/punctuation only) -> RTL, the document default.
    This is the fix for "English-only lines come out right-aligned and the
    document still looks RTL-broken".
    """
    if _HEB.search(text):
        return True
    if any(ch.isascii() and ch.isalnum() for ch in text):
        return False
    return True

def add_rtl_paragraph(doc, text, font='David', size=12, bold=False, italic=False,
                      heading_level=None):
    """Add a paragraph that renders mixed Hebrew/Latin/digit text correctly,
    auto-selecting RTL or LTR base direction from whether the line has Hebrew.

    Covers BODY paragraphs only. Table cells, headers/footers, and numbered
    lists are separate document stories: apply the same logic to each of their
    paragraphs, and add `<w:bidi/>` to the section `sectPr` for a fully RTL page.
    """
    p = doc.add_heading(level=heading_level) if heading_level else doc.add_paragraph()

    # (1) paragraph base direction: RTL when the line contains any Hebrew (a
    #     Hebrew sentence routinely embeds English terms and must still flow
    #     right-to-left); LTR for a pure-Latin line so an English-only row reads
    #     left-aligned instead of hugging the right margin.
    #     NO alignment on an RTL paragraph: w:jc is logical ("right" = line END),
    #     and the end of a bidi line is the visual LEFT, so RIGHT would left-align
    #     the Hebrew. A bidi paragraph with no w:jc starts at its START edge, the
    #     visual right (measured in Word: scripts/check_helper_alignment.py).
    base_rtl = _para_is_rtl(text)
    pPr = p._p.get_or_add_pPr()
    if base_rtl:
        pPr.append(pPr.makeelement(qn('w:bidi'), {}))
    else:
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT  # not a bidi paragraph: left is the physical left

    for segment, is_rtl in _split_by_script(text):
        run = p.add_run(segment)
        rPr = run._r.get_or_add_rPr()
        # rPr children must stay in OOXML schema order: rFonts, b, bCs, i, iCs, sz, szCs, rtl
        rPr.append(rPr.makeelement(qn('w:rFonts'), {
            qn('w:ascii'): font, qn('w:hAnsi'): font, qn('w:cs'): font}))
        if bold:
            # bold needs BOTH w:b (Latin) and w:bCs (complex script / Hebrew)
            rPr.append(rPr.makeelement(qn('w:b'), {}))
            rPr.append(rPr.makeelement(qn('w:bCs'), {}))
        if italic:
            # italic likewise needs BOTH w:i and w:iCs for Hebrew
            rPr.append(rPr.makeelement(qn('w:i'), {}))
            rPr.append(rPr.makeelement(qn('w:iCs'), {}))
        # (3) complex-script font size, so the size applies to Hebrew
        rPr.append(rPr.makeelement(qn('w:sz'),   {qn('w:val'): str(size * 2)}))
        rPr.append(rPr.makeelement(qn('w:szCs'), {qn('w:val'): str(size * 2)}))
        # (2) w:rtl on every run that is NOT an island (the Hebrew, and the spaces and
        #     punctuation around the islands); never on an island (English, numbers,
        #     dates). Without it Word draws the line left to right even inside a bidi
        #     paragraph (measured: scripts/check_mixed_order.py).
        if is_rtl:
            rPr.append(rPr.makeelement(qn('w:rtl'), {}))
    return p

doc = Document()
doc.styles['Normal'].font.name = 'David'
doc.styles['Normal'].font.size = Pt(12)

add_rtl_paragraph(doc, 'חוזה שירותים', size=18, bold=True, heading_level=1)
add_rtl_paragraph(doc, 'ההסכם נחתם בין חברת Acme בע"מ לבין הלקוח (גרסה 2).')

doc.save('contract.docx')
```

## Whole-page RTL, and writing into a template

Add `<w:bidi/>` to the section so margins, columns and page flow are RTL too. The same call works on an existing
letterhead or template: its header, footer and styles are kept.

```python
from docx.oxml import OxmlElement

def set_section_rtl(doc):
    """Page-level RTL (margins, columns, page flow). Call once, before adding content."""
    for section in doc.sections:
        sectPr = section._sectPr
        if sectPr.find(qn('w:bidi')) is not None:
            continue
        bidi = OxmlElement('w:bidi')
        # OOXML order inside sectPr: bidi comes before rtlGutter, docGrid, printerSettings, sectPrChange
        later = [e for e in (sectPr.find(qn(t)) for t in
                 ('w:rtlGutter', 'w:docGrid', 'w:printerSettings', 'w:sectPrChange')) if e is not None]
        if later:
            later[0].addprevious(bidi)
        else:
            sectPr.append(bidi)

# A letterhead or any .docx template: its header, footer and styles are kept.
doc = Document('letterhead_template.docx')
set_section_rtl(doc)
# Drop the template's placeholder body paragraphs, but never one that carries a section break.
for p in list(doc.paragraphs):
    if p._p.pPr is None or p._p.pPr.find(qn('w:sectPr')) is None:
        p._p.getparent().remove(p._p)
add_rtl_paragraph(doc, 'שורה ראשונה')
doc.save('letter.docx')
```

## Tables

A Hebrew table needs two separate fixes, and needs both:

1. **Column order, once per table:** `table.table_direction = WD_TABLE_DIRECTION.RTL` emits `<w:bidiVisual/>`, which
   mirrors the column order so the first logical column is on the right. Without it the table reads backwards. Also set
   `table.alignment = WD_TABLE_ALIGNMENT.RIGHT` so the table hugs the right margin.
2. **Text in each cell:** a cell holds its own paragraph, which `add_rtl_paragraph` does not reach. Give it `<w:bidi/>`,
   no alignment (rule 1: a physical right alignment would push the Hebrew left while the numbers stay right), and the
   same island split. `set_cell_rtl_text` does this; a cell with no Hebrew is written as one plain run, so `1,500.00` or
   `Acme Ltd.` keep their punctuation where it belongs.

Keep your rows in natural logical order. Do not reverse the column list yourself: that reverses twice once `bidiVisual` is
set. Measured in Word: a 3-column test table (Hebrew, mixed, English-only and numeric cells) has the right text in all 12
cells, the first column on the right, and every cell's text flush with its right grid line.

```python
from docx.enum.table import WD_TABLE_DIRECTION, WD_TABLE_ALIGNMENT

def set_cell_rtl_text(cell, text, font='David', size=11, bold=False):
    """Fill an RTL table cell. Reuses _split_by_script from Step 5. Gives the cell paragraph <w:bidi/> (RTL base)
    and sets NO explicit alignment: an RTL paragraph defaults to its START edge =
    visual RIGHT, so headers, Hebrew, and numbers all align flush right. Do NOT add a
    physical RIGHT alignment here, w:jc is logical (right = line END = visual LEFT in
    RTL), which is exactly what left-aligns Hebrew cells against right-aligned numbers."""
    p = cell.paragraphs[0]
    p.text = ''  # clear the empty default run
    pPr = p._p.get_or_add_pPr()
    pPr.append(pPr.makeelement(qn('w:bidi'), {}))  # RTL base -> start edge = visual right; no w:jc
    for segment, is_rtl in _split_by_script(text):
        run = p.add_run(segment)
        rPr = run._r.get_or_add_rPr()
        rPr.append(rPr.makeelement(qn('w:rFonts'), {
            qn('w:ascii'): font, qn('w:hAnsi'): font, qn('w:cs'): font}))
        if bold:
            rPr.append(rPr.makeelement(qn('w:b'), {}))
            rPr.append(rPr.makeelement(qn('w:bCs'), {}))
        rPr.append(rPr.makeelement(qn('w:sz'),   {qn('w:val'): str(size * 2)}))
        rPr.append(rPr.makeelement(qn('w:szCs'), {qn('w:val'): str(size * 2)}))
        if is_rtl:
            rPr.append(rPr.makeelement(qn('w:rtl'), {}))

def add_rtl_table(doc, headers, rows, font='David', size=11):
    """Add a Hebrew table whose COLUMNS read right-to-left (first column on the right)
    and whose cells (headers, Hebrew, numbers) all align flush right."""
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = 'Table Grid'
    table.table_direction = WD_TABLE_DIRECTION.RTL   # <-- emits <w:bidiVisual/>, the column-order fix
    table.alignment = WD_TABLE_ALIGNMENT.RIGHT       # table block hugs the right margin
    for j, h in enumerate(headers):
        set_cell_rtl_text(table.rows[0].cells[j], h, font=font, size=size, bold=True)
    for i, row in enumerate(rows, start=1):
        for j, val in enumerate(row):
            set_cell_rtl_text(table.rows[i].cells[j], str(val), font=font, size=size)
    return table

# Logical column order is left-to-right in your data; bidiVisual flips the VISUAL order to RTL.
add_rtl_table(doc,
    ['תיאור', 'כמות', 'מחיר', 'סה"כ'],
    [['ייעוץ טכני (3 שעות)', 1, '1,500.00', '1,500.00'],
     ['פיתוח Acme', 2, '600.00', '1,200.00']])
```

## Fonts

David is the classic Hebrew Word font and is what the checks ran with. Arial, Calibri, Times New Roman, Narkisim and
Miriam also carry Hebrew glyphs; the rules above are about runs and direction rather than glyphs, so they should hold, but
only David was measured here. When printing Hebrew from Python on Windows, start with
`sys.stdout.reconfigure(encoding='utf-8')`.

## Check it in Word

Two scripts in `scripts/` render the helper in Word and measure the result. They read the helper out of THIS file, so they
test exactly what you copy. Requirements: Windows, Microsoft Word, `python-docx`, `PyMuPDF`, `Pillow`.

```bash
py -X utf8 scripts/check_helper_alignment.py   # position: every Hebrew line flush with the right margin (10 pages)
py -X utf8 scripts/check_mixed_order.py        # order, punctuation and spaces: 32 mixed lines and a 12-cell table
```

Each prints what it measured and ends with `RESULT: PASS` or a list of what is off, with the drawn line next to the
expected one. Word runs hidden and read-only. A check that can only pass is decoration: both fail on the patterns in
the "Do not copy" list (the alignment check on 8 of 10 pages when the helper sets `RIGHT`, the order check on 23 of 44
items when mixed paragraphs carry no `w:rtl`).

For your own document, do the same by hand: export it to PDF from Word, look at one page of each kind (body, table,
list), and say in your report which program rendered it. Never write "checked in Word" when it was checked anywhere else.

## Not measured

Headers and footers, footnotes, text boxes, Word numbered lists, tables with merged cells, fonts other than David, and
Word versions other than 16. For these, apply the same split to each paragraph and look at the rendered page. PowerPoint
and PDF are different problems (python-pptx RTL settings; reportlab with `get_display()`) and are not covered here.
