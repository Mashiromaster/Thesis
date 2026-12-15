#!/usr/bin/env python3
"""Export the synchronized draft with editable equations and right-aligned numbers."""

import argparse
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Pt

from sync_thesis import DISPLAY_MATH, ROOT, THESIS, generated, split_equation


def render(source):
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
    raw = subprocess.check_output(
        [pandoc, "--from=markdown", "--to=docx", "--fail-if-warnings", f"--resource-path={THESIS}"],
        input=text.encode("utf-8"),
    )
    doc = Document(BytesIO(raw))
    style = json.loads((ROOT/"literature/pku_reference_style.json").read_text())
    section = doc.sections[0]
    for key, value in style["page_setup_emu"].items():
        setattr(section, key, Emu(value))
    width = section.page_width - section.left_margin - section.right_margin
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
    return doc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".docx":
        parser.error("Specify a .docx output path")
    files = generated()
    if any((THESIS/name).read_text() != text for name, text in files.items()):
        parser.error("Run tools/sync_thesis.py before exporting")
    render(files["全文.md"]).save(args.output)
