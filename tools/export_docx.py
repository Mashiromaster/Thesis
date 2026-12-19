#!/usr/bin/env python3
"""Export the synchronized draft with editable equations and right-aligned numbers."""

import argparse
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import subprocess

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Pt
from docx.text.paragraph import Paragraph

from sync_thesis import DISPLAY_MATH, ROOT, THESIS, generated, split_equation


def format_figures(doc):
    """Keep each inline figure with the single numbered caption from Markdown."""
    paragraphs = doc.paragraphs
    for index, image in enumerate(paragraphs):
        if not image._p.xpath(".//w:drawing"):
            continue
        if index + 1 == len(paragraphs) or not re.match(r"图 (?:\d+|[A-Z])\.\d+\s", paragraphs[index+1].text):
            raise ValueError(f"Missing figure caption after paragraph {index+1}")
        image.alignment = WD_ALIGN_PARAGRAPH.CENTER
        image.paragraph_format.keep_with_next = True
        image.paragraph_format.first_line_indent = Pt(0)
        image.paragraph_format.space_after = Pt(3)
        caption = paragraphs[index+1]
        caption.style = "Image Caption"
        fmt = caption.paragraph_format
        fmt.keep_together = True
        fmt.keep_with_next = False
        fmt.first_line_indent = Pt(0)
        fmt.alignment = WD_ALIGN_PARAGRAPH.LEFT
        fmt.space_before = Pt(0)
        fmt.space_after = Pt(6)
        fmt.line_spacing = Pt(15)
        runs = caption.runs
        for i, run in enumerate(runs):
            run.font.size = Pt(10.5)
            run.italic = False
            if i and run.text == " " and re.fullmatch("（[a-z]）", runs[i-1].text):
                run.text = "\u00a0"


def format_tables(doc, width):
    """Keep a numbered caption and the rows of a short data table on one page."""
    for table in doc.tables:
        previous = table._tbl.getprevious()
        if previous is None or previous.tag != qn("w:p"):
            raise ValueError("Missing table caption")
        caption = Paragraph(previous, table._parent)
        if not re.match(r"表 (?:\d+|[A-Z])\.\d+\s", caption.text):
            raise ValueError(f"Expected table caption, got {caption.text!r}")
        fmt = caption.paragraph_format
        fmt.keep_together = fmt.keep_with_next = True
        fmt.alignment = WD_ALIGN_PARAGRAPH.CENTER
        fmt.first_line_indent = Pt(0)
        fmt.space_after = Pt(3)
        for run in caption.runs:
            run.font.size = Pt(10.5)
        # Pandoc infers widths from Markdown separators, even for long Chinese labels.
        # Allow narrower numeric columns and count inline equations as visible text.
        weights = []
        for column in table.columns:
            texts = ["".join(c._tc.xpath(".//w:t/text() | .//m:t/text()")) for c in column.cells]
            longest = max(sum(0.55 if ch.isascii() else 1 for ch in text) for text in texts)
            weights.append(1.2 + min(10, max(3, longest)))
        for column, weight in zip(table.columns, weights):
            column.width = Emu(round(width * weight / sum(weights)))
            for cell in column.cells:
                cell.width = column.width
        for index, row in enumerate(table.rows):
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    fmt = paragraph.paragraph_format
                    fmt.keep_together = True
                    fmt.keep_with_next = index < len(table.rows) - 1
                    fmt.space_before = fmt.space_after = Pt(2)
                    fmt.line_spacing = 1.1
                    for run in paragraph.runs:
                        run.font.size = Pt(10.5)


def render(source, template=None, data=None, cache=None):
    from thesis_layout import layout
    # Build the printed contents from headings, omitting the static Markdown list.
    source = re.sub(r"(?ms)^# 目录\n.*?(?=^# 主要符号对照表)", "# 目录\n\n", source)
    source = source.replace("\n---\n", "\n")
    # Keep the preview number out of OMML. Word positions it at the right tab stop.
    numbers = []

    def unnumbered(block):
        body, number = split_equation(block[1])
        numbers.append(number)
        return "$$" + body + "\n$$"

    text = DISPLAY_MATH.sub(unnumbered, source)
    if len(numbers) * 2 != source.count("$$") or len(numbers) != len(set(numbers)):
        raise ValueError("Missing or duplicate display equation numbers")
    for command, alias in ((r"\thinspace", r"\,"), (r"\negthinspace", r"\!"), (r"\thickspace", r"\;")):
        text = text.replace(command, alias)
    pandoc = shutil.which("pandoc")
    if not pandoc:
        from pypandoc import get_pandoc_path
        pandoc = get_pandoc_path()
    # A paragraph below each image already carries its caption. Keep alt text
    # accessible without printing it as a second, unnumbered caption.
    raw = subprocess.check_output(
        [pandoc, "--from=markdown-implicit_figures", "--to=docx", "--fail-if-warnings", f"--resource-path={THESIS}"],
        input=text.encode("utf-8"),
    )
    doc = Document(BytesIO(raw))
    format_figures(doc)
    style = json.loads((ROOT/"literature/pku_reference_style.json").read_text())
    section = doc.sections[0]
    for key, value in style["page_setup_emu"].items():
        setattr(section, key, Emu(value))
    width = section.page_width - section.left_margin - section.right_margin
    format_tables(doc, width)
    displays = [p for p in doc.paragraphs if p._p.find(qn("m:oMathPara")) is not None]
    if len(displays) != len(numbers):
        raise ValueError(f"Pandoc converted {len(displays)} of {len(numbers)} display equations")
    for paragraph, number in zip(displays, numbers):
        # Put editable OMML and its number on the same line, without a layout table.
        wrapper = paragraph._p.find(qn("m:oMathPara"))
        equation, = wrapper.findall(qn("m:oMath"))
        for marker in paragraph._p.xpath('.//m:eqArr//m:t[text()="&"]'):
            # LibreOffice prints literal alignment ampersands in a Pandoc equation array.
            marker.text = "\u200b"
            props = OxmlElement("m:rPr")
            props.append(OxmlElement("m:aln"))
            marker.getparent().insert(0, props)
        paragraph._p.remove(wrapper)
        fmt = paragraph.paragraph_format
        fmt.keep_together = True
        fmt.space_before = fmt.space_after = Pt(6)
        fmt.line_spacing = 1.0
        fmt.alignment = WD_ALIGN_PARAGRAPH.LEFT
        fmt.tab_stops.add_tab_stop(Emu(width//2), WD_TAB_ALIGNMENT.CENTER)
        fmt.tab_stops.add_tab_stop(Emu(width), WD_TAB_ALIGNMENT.RIGHT)
        paragraph.add_run("\t")
        paragraph._p.append(equation)
        label = paragraph.add_run(f"\t({number})")
        label.font.name = style["latin_font"]
        label.font.size = Pt(12)
    layout(doc, width, template, data, cache)
    return doc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--template", type=Path, help="PKU 2024 master's form converted to .docx")
    parser.add_argument("--metadata", type=Path, help="Local cover metadata JSON")
    parser.add_argument("--pages-from", type=Path, help="Cache the contents from a first-pass PDF")
    args = parser.parse_args()
    if bool(args.template) != bool(args.metadata):
        parser.error("Provide --template and --metadata together")
    if args.output.suffix.lower() != ".docx":
        parser.error("Specify a .docx output path")
    files = generated()
    if any((THESIS/name).read_text() != text for name, text in files.items()):
        parser.error("Run tools/sync_thesis.py before exporting")
    from thesis_layout import cache_from_pdf
    data = json.loads(args.metadata.read_text()) if args.metadata else None
    cache = cache_from_pdf(args.pages_from) if args.pages_from else None
    render(files["全文.md"], args.template, data, cache).save(args.output)
