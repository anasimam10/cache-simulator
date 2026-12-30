"""
Export docs/TECHNICAL_REPORT.md and docs/TRACE_METHODOLOGY.md into clean,
minimal, black-and-white academic Microsoft Word (.docx) documents.

Design:
- Pure monochrome palette (#111111, #262626, #555555, #D4D4D4, #F7F7F7)
- Georgia serif typography with generous 1.18 line spacing and 0.85" margins
- Minimal booktabs-style tables (horizontal rules only, no noisy grid boxes)
- Clean light-gray monospace code blocks with thin left rule
- Running header and page-numbered footer (suppressed on page 1)
"""

from __future__ import annotations

import os
import re
from typing import List

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS_DIR = os.path.join(PROJECT_ROOT, "docs")

BLACK = RGBColor(0x11, 0x11, 0x11)
BODY = RGBColor(0x22, 0x22, 0x22)
MUTED = RGBColor(0x55, 0x55, 0x55)
CODE_FG = RGBColor(0x1F, 0x1F, 0x1F)

RULE_DARK = "111111"
RULE_MID = "888888"
RULE_LIGHT = "D9D9D9"
SUBTLE_BG = "F5F5F5"
CODE_BG = "F7F7F7"

BODY_FONT = "Georgia"
MONO_FONT = "Consolas"


def _set_cell_shading(cell, fill_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top=65, bottom=65, left=95, right=95) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _set_cell_borders(cell, top=None, bottom=None, left=None, right=None) -> None:
    """Apply minimal horizontal-only booktabs borders to a table cell."""
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = OxmlElement("w:tcBorders")
    for side, spec in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        el = OxmlElement(f"w:{side}")
        if spec is None:
            el.set(qn("w:val"), "none")
        else:
            sz, color = spec
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), color)
        tcBorders.append(el)
    tcPr.append(tcBorders)


def _clear_table_borders(table) -> None:
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none"/><w:left w:val="none"/><w:bottom w:val="none"/>'
        '<w:right w:val="none"/><w:insideH w:val="none"/><w:insideV w:val="none"/>'
        "</w:tblBorders>"
    )
    tblPr.append(borders)


def _set_paragraph_shading(paragraph, fill_hex: str) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill_hex}"/>')
    pPr.append(shd)


def _set_paragraph_border_left(paragraph, color_hex: str = "CCCCCC", sz: str = "12") -> None:
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="10" w:color="{color_hex}"/>'
        f'<w:top w:val="single" w:sz="4" w:space="6" w:color="{CODE_BG}"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="6" w:color="{CODE_BG}"/>'
        f'<w:right w:val="single" w:sz="4" w:space="8" w:color="{CODE_BG}"/>'
        "</w:pBdr>"
    )
    pPr.append(pBdr)


def _set_bottom_rule(paragraph, color_hex: str = RULE_LIGHT, sz: str = "6", space: str = "4") -> None:
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="{space}" w:color="{color_hex}"/>'
        "</w:pBdr>"
    )
    pPr.append(pBdr)


def _add_page_number_field(paragraph) -> None:
    run_pre = paragraph.add_run("Page ")
    run_pre.font.name = BODY_FONT
    run_pre.font.size = Pt(8.5)
    run_pre.font.color.rgb = MUTED

    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")

    r = paragraph.add_run()
    r.font.name = BODY_FONT
    r.font.size = Pt(8.5)
    r.font.color.rgb = MUTED
    r._r.append(fld_begin)
    r._r.append(instr)
    r._r.append(fld_end)


def _clean_latex(text: str) -> str:
    text = text.replace("\\text{", "").replace("\\frac{", "(").replace("}{", " / ")
    text = text.replace("\\log_2", "log₂").replace("\\times", "×").replace("\\cdot", "·")
    text = text.replace("\\in", "∈").replace("\\rightarrow", "→")
    text = text.replace("{{", "{").replace("}}", "}")
    text = re.sub(r"\$([^$]+)\$", lambda m: m.group(1).replace("}", ""), text)
    return text


_INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*|\[[^\]]+\]\([^)]+\))")


def _add_inline_runs(paragraph, text: str, base_size: float = 9.8, base_color=BODY) -> None:
    text = _clean_latex(text)
    pos = 0
    for m in _INLINE_RE.finditer(text):
        if m.start() > pos:
            r = paragraph.add_run(text[pos : m.start()])
            r.font.name = BODY_FONT
            r.font.size = Pt(base_size)
            r.font.color.rgb = base_color
        tok = m.group(0)
        if tok.startswith("**") and tok.endswith("**"):
            r = paragraph.add_run(tok[2:-2])
            r.bold = True
            r.font.name = BODY_FONT
            r.font.size = Pt(base_size)
            r.font.color.rgb = BLACK
        elif tok.startswith("`") and tok.endswith("`"):
            r = paragraph.add_run(tok[1:-1])
            r.font.name = MONO_FONT
            r.font.size = Pt(base_size - 1.0)
            r.font.color.rgb = BLACK
        elif tok.startswith("*") and tok.endswith("*"):
            r = paragraph.add_run(tok[1:-1])
            r.italic = True
            r.font.name = BODY_FONT
            r.font.size = Pt(base_size)
            r.font.color.rgb = base_color
        elif tok.startswith("["):
            lm = re.match(r"\[([^\]]+)\]\(([^)]+)\)", tok)
            if lm:
                r = paragraph.add_run(lm.group(1))
                r.underline = True
                r.font.name = BODY_FONT
                r.font.size = Pt(base_size)
                r.font.color.rgb = BLACK
        pos = m.end()
    if pos < len(text):
        r = paragraph.add_run(text[pos:])
        r.font.name = BODY_FONT
        r.font.size = Pt(base_size)
        r.font.color.rgb = base_color


def _add_table(doc: Document, rows: List[List[str]]) -> None:
    if not rows:
        return
    cols = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    _clear_table_borders(table)

    last_row_idx = len(rows) - 1
    for ri, row in enumerate(rows):
        for ci in range(cols):
            val = row[ci] if ci < len(row) else ""
            cell = table.cell(ri, ci)
            _set_cell_margins(cell, top=65, bottom=65, left=85, right=85)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.12

            if ri == 0:
                _set_cell_shading(cell, SUBTLE_BG)
                _set_cell_borders(cell, top=(10, RULE_DARK), bottom=(8, RULE_DARK))
                r = p.add_run(val.replace("**", "").replace("`", ""))
                r.bold = True
                r.font.name = BODY_FONT
                r.font.size = Pt(8.6)
                r.font.color.rgb = BLACK
            else:
                b_spec = (10, RULE_DARK) if ri == last_row_idx else (4, RULE_LIGHT)
                _set_cell_borders(cell, bottom=b_spec)
                _add_inline_runs(p, val, base_size=8.4, base_color=BODY)

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(8)


def _add_cover_page(doc: Document, report_type: str, title: str, subtitle: str) -> None:
    """Create a centered UIT University cover page matching the reference layout."""
    logo_path = os.path.join(DOCS_DIR, "uit_logo.png")
    if os.path.isfile(logo_path):
        p_logo = doc.add_paragraph()
        p_logo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_logo.paragraph_format.space_before = Pt(18)
        p_logo.paragraph_format.space_after = Pt(14)
        p_logo.add_run().add_picture(logo_path, width=Inches(2.45))

    def _center_line(text: str, size: float, bold: bool = False, color=BLACK, before: float = 2, after: float = 4, italic: bool = False) -> None:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(before)
        p.paragraph_format.space_after = Pt(after)
        p.paragraph_format.line_spacing = 1.2
        r = p.add_run(text)
        r.bold = bold
        r.italic = italic
        r.font.name = BODY_FONT
        r.font.size = Pt(size)
        r.font.color.rgb = color

    _center_line("UIT UNIVERSITY", 16, bold=True, color=BLACK, before=4, after=4)
    _center_line("DEPARTMENT OF COMPUTER SCIENCE", 10.5, bold=True, color=BLACK, before=0, after=3)
    _center_line("BACHELOR OF SCIENCE (COMPUTER SCIENCE / SOFTWARE ENGINEERING)", 9.5, bold=True, color=BLACK, before=0, after=42)

    _center_line(report_type, 13, bold=True, color=BLACK, before=0, after=8)
    _center_line(title, 20, bold=True, color=BLACK, before=0, after=10)
    _center_line(subtitle, 10.5, bold=False, color=BODY, before=0, after=36)

    _center_line("COURSE", 10, bold=True, color=BLACK, before=0, after=4)
    _center_line("Computer Organization and Assembly Language (COAL)", 10, bold=False, color=BODY, before=0, after=22)

    _center_line("SUBMITTED BY", 10, bold=True, color=BLACK, before=0, after=6)
    _center_line("Haroon Afzal  |  25SP-022-CS", 10.5, bold=False, color=BODY, before=0, after=38)

    _center_line("December 2026", 9.5, bold=False, color=MUTED, before=0, after=3)
    _center_line("Department of Computer Science | UIT University", 9.5, bold=False, color=MUTED, before=0, after=0)

    doc.add_page_break()


def markdown_to_docx(
    md_path: str,
    docx_path: str,
    header_label: str,
    cover_spec: tuple[str, str, str] | None = None,
) -> None:
    doc = Document()

    for sec in doc.sections:
        sec.top_margin = Inches(0.85)
        sec.bottom_margin = Inches(0.8)
        sec.left_margin = Inches(0.85)
        sec.right_margin = Inches(0.85)
        sec.different_first_page_header_footer = True

        # Minimal running header (pages 2+)
        hdr = sec.header.paragraphs[0]
        hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hdr.paragraph_format.space_after = Pt(6)
        hr = hdr.add_run(header_label)
        hr.font.name = BODY_FONT
        hr.font.size = Pt(8.2)
        hr.font.color.rgb = MUTED
        _set_bottom_rule(hdr, color_hex=RULE_LIGHT, sz="4", space="4")

        # Minimal centered page number footer (pages 2+)
        ftr = sec.footer.paragraphs[0]
        ftr.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_page_number_field(ftr)

    normal = doc.styles["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(9.8)
    normal.font.color.rgb = BODY
    normal.paragraph_format.line_spacing = 1.18

    if cover_spec:
        _add_cover_page(doc, *cover_spec)

    base_dir = os.path.dirname(md_path)
    with open(md_path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Fenced code block
        if stripped.startswith("```"):
            i += 1
            code_lines: List[str] = []
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(10)
            p.paragraph_format.left_indent = Inches(0.1)
            p.paragraph_format.right_indent = Inches(0.1)
            p.paragraph_format.line_spacing = 1.15
            _set_paragraph_shading(p, CODE_BG)
            _set_paragraph_border_left(p, color_hex="B8B8B8", sz="10")
            r = p.add_run("\n".join(code_lines))
            r.font.name = MONO_FONT
            r.font.size = Pt(8.0)
            r.font.color.rgb = CODE_FG
            continue

        # Markdown table
        if stripped.startswith("|") and i + 1 < n and lines[i + 1].strip().startswith("|"):
            tbl_rows: List[List[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                raw = lines[i].strip().strip("|")
                cells = [c.strip() for c in raw.split("|")]
                if not all(set(c.replace("-", "").replace(":", "").strip()) == set() for c in cells):
                    tbl_rows.append(cells)
                i += 1
            _add_table(doc, tbl_rows)
            continue

        # Image embed
        img_m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", stripped)
        if img_m:
            alt, rel_src = img_m.group(1), img_m.group(2)
            img_path = os.path.normpath(os.path.join(base_dir, rel_src))
            if os.path.isfile(img_path):
                p_img = doc.add_paragraph()
                p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_img.paragraph_format.space_before = Pt(10)
                p_img.paragraph_format.space_after = Pt(3)
                p_img.paragraph_format.keep_with_next = True
                p_img.add_run().add_picture(img_path, width=Inches(6.4))
                if alt:
                    p_cap = doc.add_paragraph()
                    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_cap.paragraph_format.space_after = Pt(12)
                    rc = p_cap.add_run(f"Figure — {alt}")
                    rc.italic = True
                    rc.font.name = BODY_FONT
                    rc.font.size = Pt(8.5)
                    rc.font.color.rgb = MUTED
            i += 1
            continue

        # Horizontal rule
        if stripped == "---":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(10)
            _set_bottom_rule(p, color_hex=RULE_LIGHT, sz="6", space="2")
            i += 1
            continue

        # Headings (strict monochrome hierarchy)
        if stripped.startswith("# "):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(10)
            p.paragraph_format.line_spacing = 1.15
            p.paragraph_format.keep_with_next = True
            r = p.add_run(stripped[2:])
            r.bold = True
            r.font.name = BODY_FONT
            r.font.size = Pt(17.5)
            r.font.color.rgb = BLACK
            _set_bottom_rule(p, color_hex=RULE_DARK, sz="12", space="6")
            i += 1
            continue

        if stripped.startswith("## "):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(18)
            p.paragraph_format.space_after = Pt(7)
            p.paragraph_format.keep_with_next = True
            r = p.add_run(stripped[3:])
            r.bold = True
            r.font.name = BODY_FONT
            r.font.size = Pt(12.5)
            r.font.color.rgb = BLACK
            _set_bottom_rule(p, color_hex=RULE_MID, sz="6", space="3")
            i += 1
            continue

        if stripped.startswith("### "):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(13)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.keep_with_next = True
            r = p.add_run(stripped[4:])
            r.bold = True
            r.font.name = BODY_FONT
            r.font.size = Pt(10.6)
            r.font.color.rgb = BLACK
            i += 1
            continue

        if stripped.startswith("#### "):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(10)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.keep_with_next = True
            r = p.add_run(stripped[5:])
            r.bold = True
            r.italic = True
            r.font.name = BODY_FONT
            r.font.size = Pt(9.8)
            r.font.color.rgb = BODY
            i += 1
            continue

        if not stripped:
            i += 1
            continue

        # Bullet list
        if stripped.startswith("- ") or stripped.startswith("* "):
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.line_spacing = 1.18
            _add_inline_runs(p, stripped[2:], base_size=9.6)
            i += 1
            continue

        # Numbered list
        num_m = re.match(r"^\d+\.\s+(.*)$", stripped)
        if num_m:
            p = doc.add_paragraph(style="List Number")
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.line_spacing = 1.18
            _add_inline_runs(p, num_m.group(1), base_size=9.6)
            i += 1
            continue

        # Regular paragraph
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(6)
        p.paragraph_format.line_spacing = 1.18
        _add_inline_runs(p, stripped, base_size=9.8)
        i += 1

    doc.save(docx_path)
    print(f"Saved: {docx_path} ({os.path.getsize(docx_path) // 1024} KB)")


def main() -> None:
    markdown_to_docx(
        os.path.join(DOCS_DIR, "TECHNICAL_REPORT.md"),
        os.path.join(DOCS_DIR, "TECHNICAL_REPORT.docx"),
        "UIT UNIVERSITY | CONFIGURABLE CACHE SIMULATOR",
        cover_spec=(
            "TECHNICAL REPORT",
            "Configurable Cache Simulator",
            "Characterizing Cache Performance Across Diverse Memory-Access Workloads: Associativity, Block Size & Replacement Policies",
        ),
    )
    markdown_to_docx(
        os.path.join(DOCS_DIR, "TRACE_METHODOLOGY.md"),
        os.path.join(DOCS_DIR, "TRACE_METHODOLOGY.docx"),
        "UIT UNIVERSITY | TRACE GENERATION METHODOLOGY",
        cover_spec=(
            "METHODOLOGY REPORT",
            "Memory-Access Trace Generation",
            "Deterministic Byte-Addressed Execution Tracing Across Category A & Category B Workloads",
        ),
    )


if __name__ == "__main__":
    main()
