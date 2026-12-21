"""PKU master's thesis typesetting. The official form and personal fields stay local."""
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile
import re

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align, WD_TAB_ALIGNMENT, WD_TAB_LEADER, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor
from docx.text.paragraph import Paragraph

from thesis_tables import OUTER_RULE, HEADER_RULE

LATIN = "Times New Roman"
SONG, HEI = "宋体", "黑体"


def node(tag, **attrs):
    e = OxmlElement("w:" + tag)
    for key, value in attrs.items():
        e.set(qn("w:" + key), str(value))
    return e


def font(obj, size, cjk=SONG, latin=LATIN, bold=None):
    obj.font.name = latin
    obj.font.size = Pt(size)
    obj.font.color.rgb = RGBColor(0, 0, 0)
    if bold is not None:
        obj.font.bold = bold
    faces = obj.element.get_or_add_rPr().rFonts
    for k in list(faces.attrib):
        if "theme" in k.lower():
            del faces.attrib[k]
    faces.set(qn("w:eastAsia"), cjk)


def block(p, align=Align.JUSTIFY, indent=0, before=0, after=0, spacing=20):
    fmt = p.paragraph_format
    fmt.alignment = align
    fmt.first_line_indent = Pt(indent)
    fmt.space_before, fmt.space_after = Pt(before), Pt(after)
    fmt.line_spacing = Pt(spacing) if spacing > 5 else spacing
    fmt.widow_control = True
    return fmt


def field(p, instruction, value):
    p.add_run()._r.append(node("fldChar", fldCharType="begin"))
    instr = node("instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " " + instruction + " "
    p.add_run()._r.append(instr)
    p.add_run()._r.append(node("fldChar", fldCharType="separate"))
    p.add_run(str(value))
    p.add_run()._r.append(node("fldChar", fldCharType="end"))


def styles(doc):
    for name in ("Normal", "Body Text", "First Paragraph", "Block Text", "Image Caption",
                 "Caption", "Footnote Text", "Bibliography", "Heading 1", "Heading 2", "Heading 3"):
        s = next(style for style in doc.styles if style.name == name)
        prop = s.element.get_or_add_rPr()
        prop.clear()
        font(s, 12)
        block(s)
    s = doc.styles["Hyperlink"]
    s.element.get_or_add_rPr().clear()
    s.font.color.rgb = RGBColor(0, 0, 0)
    s.font.underline = False
    for level, size in enumerate((16, 14, 13), 1):
        s = doc.styles[f"Heading {level}"]
        font(s, size, HEI, bold=True)
        block(s, Align.CENTER if level == 1 else Align.LEFT, before=12 if level == 3 else 24,
              after=18 if level == 1 else 6, spacing=1.0 if level == 1 else 20)
        s.paragraph_format.keep_together = s.paragraph_format.keep_with_next = True
    font(doc.styles["Footnote Text"], 9)
    block(doc.styles["Footnote Text"], spacing=1.0)
    font(doc.styles["Bibliography"], 10.5)
    font(doc.styles["Image Caption"], 11)


def manuscript(doc):
    for shape in doc.inline_shapes:
        factor = min(Cm(15.6)/shape.width, Cm(16.6)/shape.height)
        width, height = shape.width, shape.height
        shape.width, shape.height = Emu(round(width*factor)), Emu(round(height*factor))
    section = ""
    for p in doc.paragraphs:
        t = p.text
        if p.style.name.startswith("Heading"):
            if p.style.name == "Heading 1":
                section = t
            label = re.sub(r"^((?:第[一二三四五六]章|(?:\d+|[A-Z])(?:\.\d+)+)) ", r"\1　", t)
            if t != label:
                p.text = label
            if t == "ABSTRACT":
                block(p, Align.CENTER, before=8, after=6)
                for r in p.runs:
                    font(r, 12, latin="Arial", bold=True)
            continue
        if p._p.xpath(".//w:drawing"):
            block(p, Align.CENTER, before=6, spacing=1.0).keep_with_next = True
        elif p.style.name == "Image Caption" or (p._p.getnext() is not None and p._p.getnext().tag == qn("w:tbl")):
            pic = p.style.name == "Image Caption"
            fmt = block(p, Align.CENTER, before=6 if pic else 12, after=12 if pic else 10, spacing=1.0)
            fmt.keep_together, fmt.keep_with_next = True, not pic
            # The separator can occupy its own run in the Pandoc document.
            pos = re.match(r"^[图表] \d+\.\d+", t).end()
            for r in p.runs:
                font(r, 12 if not pic and r.text.isascii() else 11, bold=False if not pic else None)
                if 0 <= pos < len(r.text):
                    r.text = r.text[:pos] + "　" + r.text[pos+1:]
                pos -= len(r.text)
        elif t.startswith("An FPGA-Based"):
            block(p, Align.CENTER, before=24, after=18, spacing=1.0)
            p.text = t.replace("System for Micro-", "System\nfor Micro-")
            for r in p.runs:
                font(r, 16, latin="Arial", bold=True)
        elif t.startswith(("关键词", "KEY WORDS")):
            fmt = block(p, Align.LEFT, before=96 if t.startswith("KEY") else 165)
            fmt.keep_together = True
        elif section == "主要符号对照表":
            fmt = block(p, Align.LEFT, spacing=19)
            fmt.tab_stops.add_tab_stop(Cm(3.2))
            for r in p.runs:
                if "　" in r.text:
                    r.text = r.text.replace("　", "\t", 1)
                    break
        elif section == "参考文献":
            p.style = "Bibliography"
            fmt = block(p, Align.JUSTIFY, indent=-21, before=3, spacing=16)
            fmt.left_indent = Pt(21)
            fmt.keep_together = True
            for r in p.runs:
                font(r, 10.5)
        elif t.startswith("\t") and p._p.xpath("./m:oMath"):
            p.paragraph_format.first_line_indent = Pt(0)
        elif p.style.name == "Block Text":
            fmt = block(p, indent=0, before=3, after=3)
            fmt.left_indent = fmt.right_indent = Pt(24)
            fmt.keep_together = True
        else:
            follows_table = p._p.getprevious() is not None and p._p.getprevious().tag == qn("w:tbl")
            fmt = block(p, indent=24, before=9 if follows_table else 0)
            if p._p.xpath(".//m:oMath"):
                fmt.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
            if t.endswith(("为", "得", "有", "如下", "表示为", "得到")):
                fmt.keep_with_next = True

        if section != "参考文献":
            for r in p.runs:
                if re.fullmatch(r"\[\d+(?:[-,，]\d+)*\]", r.text):
                    r.font.superscript = True


def format_tables(doc, width, specs):
    """Typeset only the native data tables, before adding the official cover."""
    if len(doc.tables) != len(specs):
        raise ValueError("The number of source tables differs from the Word document")
    for table, spec in zip(doc.tables, specs):
        previous = table._tbl.getprevious()
        if previous is None or previous.tag != qn("w:p"):
            raise ValueError(f"Missing caption for table {spec.number}")
        caption = Paragraph(previous, table._parent)
        if caption.text != spec.caption.replace("　", " ", 1):
            raise ValueError(f"Unexpected table caption: {caption.text!r}")
        if (len(table.rows), len(table.columns)) != (len(spec.rows), len(spec.rows[0])):
            raise ValueError(f"Cell count changed during conversion of table {spec.number}")

        size, widths = spec.measure(Emu(width).pt)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        for col, points in zip(table.columns, widths):
            col.width = Pt(points)
            for cell in col.cells:
                cell.width = col.width

        props = table._tbl.tblPr
        for el in props.xpath("./w:tblBorders | ./w:tblStyle | ./w:tblCellMar | ./w:tblLook"):
            props.remove(el)
        table_width = props.find(qn("w:tblW"))
        table_width.set(qn("w:type"), "dxa")
        table_width.set(qn("w:w"), str(sum(col.width.twips for col in table.columns)))
        borders = node("tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            if edge in ("top", "bottom"):
                borders.append(node(edge, val="single", sz=round(8*OUTER_RULE), color="000000"))
            else:
                borders.append(node(edge, val="nil"))
        props.find(qn("w:tblLayout")).addprevious(borders)
        margins = node("tblCellMar")
        for edge in ("top", "left", "bottom", "right"):
            margins.append(node(edge, w=0, type="dxa"))
        props.append(margins)
        last = len(table.rows)-1
        for i, row in enumerate(table.rows):
            trpr = row._tr.get_or_add_trPr()
            for el in trpr.xpath("./w:tblHeader | ./w:cantSplit"):
                trpr.remove(el)
            trpr.append(node("cantSplit"))
            if i == 0:
                trpr.append(node("tblHeader"))
            pitch = 17 if row._tr.xpath(".//m:oMath") else 1.2*size
            for j, cell in enumerate(row.cells):
                tcpr = cell._tc.get_or_add_tcPr()
                for el in tcpr.xpath("./w:tcBorders | ./w:shd | ./w:tcMar"):
                    tcpr.remove(el)
                if i == 0:
                    edges = node("tcBorders")
                    edges.append(node("bottom", val="single", sz=round(8*HEADER_RULE), color="000000"))
                    tcpr.append(edges)
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                for p in cell.paragraphs:
                    p.style = "Normal"
                    fmt = block(p, Align.CENTER if j else Align.LEFT, before=3 if i<2 else 0,
                                after=3 if i in (0,last) else 0, spacing=pitch)
                    fmt.keep_together = True
                    fmt.keep_with_next = i != last
                    for r in p.runs:
                        font(r, size, bold=False)


def cover(doc, title, template, data):
    form = Document(template)
    items = [p.text for p in form.paragraphs]
    if items[16] != "版权声明" or items[157] != "原创性声明" or "使用授权" not in items[163]:
        raise ValueError("Expected the 2024 PKU master's form converted to DOCX")
    with ZipFile(template) as z:
        logo = z.read("word/media/image1.png")
    if "".join("".join(data["title_lines"]).split()) != "".join(title.text.split()):
        raise ValueError("The two cover lines do not match the manuscript title")
    title.clear()
    title.style = "Normal"
    block(title, Align.CENTER, spacing=1.0, after=10)
    title.add_run().add_picture(BytesIO(logo), width=Cm(8.45))
    anchor = doc.paragraphs[1]

    def insert(text="", size=16, before=0, after=0, spacing=1.0):
        p = anchor.insert_paragraph_before(style="Normal")
        block(p, Align.CENTER, before=before, after=after, spacing=spacing)
        font(p.add_run(text), size)
        return p

    diploma = insert("硕士研究生学位论文", 32, after=0)
    font(diploma.runs[0], 32, HEI, bold=True)

    def rows(entries, widths, size, height):
        table = doc.add_table(rows=len(entries), cols=2)
        anchor._p.addprevious(table._tbl)
        table.autofit = False
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        for col, width in zip(table.columns, widths):
            col.width = Cm(width)
            for cell in col.cells:
                cell.width = Cm(width)
        for i, (label, value) in enumerate(entries):
            row = table.rows[i]
            row.height = Pt(height)
            for j, cell in enumerate(row.cells):
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.BOTTOM
                p = cell.paragraphs[0]
                block(p, Align.CENTER if j else Align.RIGHT, spacing=1.0)
                run = p.add_run((label, value)[j])
                if size == 26:
                    font(run, size if j else 22, HEI if j else SONG, bold=bool(j))
                else:
                    font(run, 16 if j else 15, "仿宋" if j else HEI, bold=not j)
                if j:
                    edges = node("tcBorders")
                    edges.append(node("bottom", val="single", sz=4, color="333333"))
                    cell._tc.get_or_add_tcPr().append(edges)

    insert(spacing=60)
    rows([("题目：", data["title_lines"][0]), ("", data["title_lines"][1])], (3.2, 10.5), 26, 42)
    insert(spacing=66)
    rows(list(zip(("姓　　名：", "学　　号：", "院　　系：", "专　　业：", "研究方向：", "导　　师："),
                  (data[k] for k in ("author", "student", "school", "major", "field", "supervisor")))),
         (3.2, 8.9), 16, 33)
    insert(data["date"], before=75)
    copyright_title = insert(items[16], before=250, after=20)
    copyright_title.paragraph_format.page_break_before = True
    font(copyright_title.runs[0], 16, HEI, bold=True)
    block(insert(items[18], 12), indent=24)
    abstract = next(p for p in doc.paragraphs if p.text == "ABSTRACT")
    for line in (f"{data['author_en']} ({data['major_en']})", "Directed by: " + data["supervisor_en"]):
        p = abstract.insert_paragraph_before(line, "Normal")
        block(p, Align.CENTER)

    for i in (156, 157, 159, 161, 163, 164, 166, 167, 168, 169, 170, 172, 176, 177):
        text = items[i].strip()
        if 167 <= i <= 170:
            text = f"（{i-166}）" + text
        p = doc.add_paragraph(style="Normal")
        if i in (156, 157, 163):
            block(p, Align.CENTER, before=19 if i == 163 else 10, after=8, spacing=1.0)
            font(p.add_run(text), 16 if i == 156 else 14, HEI, bold=True)
        else:
            block(p, Align.CENTER if i in (164, 172) else Align.JUSTIFY,
                  indent=24 if i not in (164, 172) else 0,
                  before=22 if i in (161, 176) else 0)
            font(p.add_run(text), 12 if i not in (164, 172) else 10.5)


def contents(doc, width, cache):
    """Use real heading bookmarks and PAGEREF fields. Cache page values from a previous PDF."""
    headings = [p for p in doc.paragraphs if p.style.name.startswith("Heading")]
    headings = headings[next(i for i,p in enumerate(headings) if p.text.startswith("第一章")):]
    anchor = next(p for p in doc.paragraphs if p.text == "主要符号对照表")
    if cache and any(h.text not in cache for h in headings):
        raise ValueError("Some headings have changed. Render a new first-pass PDF.")
    if not cache:
        doc.settings.element.append(node("updateFields", val="true"))
    for i, h in enumerate(headings):
        ident, name = 20000+i, f"ThesisSection{i:03}"
        h._p.insert(1, node("bookmarkStart", id=ident, name=name))
        h._p.append(node("bookmarkEnd", id=ident))
        depth = int(h.style.name[-1])
        p = anchor.insert_paragraph_before(style="Normal")
        fmt = block(p, Align.LEFT, before=6 if depth == 1 else 0)
        fmt.keep_with_next = depth == 1
        fmt.left_indent = Pt((depth-1)*12)
        fmt.tab_stops.add_tab_stop(Emu(width-10000), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        font(p.add_run(h.text + "\t"), 12, HEI if depth == 1 else SONG, bold=depth == 1)
        field(p, "PAGEREF " + name + " \\h", cache.get(h.text, "…"))


def pagination(doc):
    doc.settings.odd_and_even_pages_header_footer = True
    base = doc.sections[0]
    base.header_distance, base.footer_distance = Cm(2), Cm(1.75)
    sect = base._sectPr
    for e in sect.xpath(".//w:numRestart"):
        e.set(qn("w:val"), "eachPage")
    starts = []
    for p in doc.paragraphs:
        text = p.text
        if text.startswith("An FPGA-Based"):
            starts.append((p, "ABSTRACT"))
        elif p.style.name == "Heading 1" and text != "ABSTRACT":
            starts.append((p, text))
        elif text.startswith("北京大学学位论文原创性声明和使用"):
            starts.append((p, None))
    if starts[0][0]._p is not doc.paragraphs[0]._p:
        starts.insert(0, (doc.paragraphs[0], None))
    for p, label in starts[1:]:
        prev = p._p.getprevious()
        while prev.tag != qn("w:p"):
            prev = prev.getprevious()
        prev.get_or_add_pPr().append(deepcopy(sect))
    assert len(starts) == len(doc.sections)
    roman = True
    for section, (_, label) in zip(doc.sections, starts):
        if label and label.startswith("第一章"):
            roman = False
        for even, header, footer in [(False, section.header, section.footer),
                                     (True, section.even_page_header, section.even_page_footer)]:
            header.is_linked_to_previous = False
            footer.is_linked_to_previous = False
            if label is None:
                continue
            head, foot = header.paragraphs[0], footer.paragraphs[0]
            head.style = foot.style = "Normal"
            block(head, Align.CENTER, spacing=1.0)
            borders = node("pBdr")
            borders.append(node("bottom", val="single", sz=6, space=2, color="000000"))
            head._p.get_or_add_pPr().append(borders)
            font(head.add_run("北京大学硕士学位论文" if even else label), 10.5)
            block(foot, Align.CENTER, spacing=1.0)
            field(foot, "PAGE", "I" if roman else "1")
            for r in foot.runs:
                font(r, 10.5)
        if label is not None:
            page = node("pgNumType", fmt="upperRoman" if roman else "decimal")
            if label == "摘要" or label.startswith("第一章"):
                page.set(qn("w:start"), "1")
            section._sectPr.append(page)


def cache_from_pdf(filename):
    """Collect printed page numbers from the heading destinations of our PDF."""
    from pypdf import PdfReader
    pdf = PdfReader(filename)

    def walk(tree):
        for dest in tree:
            if isinstance(dest, list):
                yield from walk(dest)
            else:
                yield dest.title, pdf.get_destination_page_number(dest)

    positions = list(walk(pdf.outline))
    first = next(page for title, page in positions if title.startswith("第一章"))
    return {title: page-first+1 for title, page in positions if page >= first}


def layout(doc, width, template=None, data=None, cache=None):
    styles(doc)
    title = doc.paragraphs[0]
    manuscript(doc)
    if template:
        cover(doc, title, template, data)
    else:
        title._p.getparent().remove(title._p)
    contents(doc, width, cache or {})
    pagination(doc)
