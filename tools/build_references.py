#!/usr/bin/env python3
"""Build the thesis bibliography and its PKU-formatted Word edition."""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THESIS = ROOT / "毕业论文初稿"
DATA = ROOT / "literature" / "references.json"
STYLE = ROOT / "literature" / "pku_reference_style.json"


def author_text(paper):
    names = []
    for author in paper["authors"][:3]:
        given = " ".join(author.get("given", "").split())
        names.append((author["family"].upper() + " " + given).strip())
    if paper["author_count"] > 3:
        names.append("et al")
    return ", ".join(names).rstrip(".")


def entry_text(paper):
    if paper["type"] == "proceedings-article":
        return (f"{author_text(paper)}. {paper['title'].rstrip('.')}[C/OL]//"
                f"{paper['booktitle']}. {paper['year']}[{paper['access_date']}]. {paper['url']}.")
    issue = f"({paper['issue']})" if paper.get("issue") else ""
    pages = paper["pages"].replace("–", "-").replace("−", "-")
    return (
        f"{author_text(paper)}. {paper['title'].rstrip('.')}[J]. "
        f"{paper['journal']}, {paper['year']}, {paper['volume']}{issue}: {pages}."
    )


def markdown(papers):
    lines = ["# 参考文献", ""]
    for paper in papers:
        doi = paper["doi"]
        lines.extend([
            f"[{paper['number']}] {entry_text(paper)} DOI: [{doi}](https://doi.org/{doi}).",
            "",
        ])
    return "\n".join(lines)


def bibtex(papers):
    entries = []
    for paper in papers:
        authors = " and ".join(
            f"{author['family']}, {author.get('given', '')}".rstrip(", ")
            for author in paper["authors"]
        )
        fields = {"author": authors, "title": paper["title"],
                  "journal": paper.get("journal", ""), "booktitle": paper.get("booktitle", ""), "year": str(paper["year"]),
                  "volume": paper.get("volume", ""), "number": paper.get("issue", ""),
                  "pages": paper.get("pages", "").replace("–", "-").replace("-", "--"),
                  "doi": paper["doi"]}
        body = ",\n".join(f"  {key} = {{{value}}}" for key, value in fields.items() if value)
        kind="article" if paper["type"]=="journal-article" else "inproceedings"
        entries.append(f"@{kind}{{{paper['id']},\n{body}\n}}")
    return "\n\n".join(entries) + "\n"


def word_document(papers, settings):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Emu, Pt, RGBColor

    document = Document()
    for name, value in settings["page_setup_emu"].items():
        setattr(document.sections[0], name, Emu(value))
    normal = document.styles["Normal"]
    normal.font.name = settings["latin_font"]
    normal.font.size = Pt(settings["reference_font_pt"])
    normal.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), settings["cjk_font"])
    heading = document.add_paragraph(style="Heading 1")
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    heading.paragraph_format.space_before = Pt(0)
    heading.paragraph_format.space_after = Pt(16)
    heading.paragraph_format.keep_with_next = True
    title = heading.add_run("参考文献")
    title.font.name = settings["heading_font"]
    title.font.size = Pt(settings["heading_pt"])
    title.font.bold = True
    title.font.color.rgb = RGBColor(0, 0, 0)
    title._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), settings["heading_font"])

    for paper in papers:
        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        layout = paragraph.paragraph_format
        layout.left_indent = Pt(settings["hanging_indent_pt"])
        layout.first_line_indent = Pt(-settings["hanging_indent_pt"])
        layout.tab_stops.add_tab_stop(Pt(settings["hanging_indent_pt"]))
        layout.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        layout.line_spacing = Pt(settings["line_spacing_pt"])
        layout.space_before = Pt(settings["space_before_pt"])
        layout.space_after = Pt(settings["space_after_pt"])
        layout.keep_together = True
        paragraph.add_run(f"[{paper['number']}]\t{entry_text(paper)} DOI: ")
        hyperlink = OxmlElement("w:hyperlink")
        relationship = document.part.relate_to(
            "https://doi.org/" + paper["doi"],
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
            is_external=True,
        )
        hyperlink.set(qn("r:id"), relationship)
        run = OxmlElement("w:r")
        text = OxmlElement("w:t")
        text.text = paper["doi"]
        run.append(text)
        hyperlink.append(run)
        paragraph._p.append(hyperlink)

    document.core_properties.title = "参考文献"
    document.core_properties.subject = "基于 FPGA的智能微纳光学控制系统"
    document.core_properties.author = ""
    output = THESIS / "参考文献_北大硕士格式.docx"
    document.save(output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--docx", action="store_true")
    args = parser.parse_args()
    papers = json.loads(DATA.read_text())
    assert len(papers) == 61
    assert [p["number"] for p in papers] == list(range(1, 62))
    assert len({p["doi"].lower() for p in papers}) == 61
    assert sum(p["type"] == "journal-article" for p in papers) == 60
    assert sum(p["type"] == "proceedings-article" for p in papers) == 1
    for paper in papers:
        assert paper["authors"], f"Missing authors: {paper['id']}"
        assert all(author["family"] for author in paper["authors"][:3]), paper["id"]
        fields=("title", "journal", "year", "volume", "pages") if paper["type"]=="journal-article" else ("title","booktitle","year","url","access_date")
        assert all(paper.get(field) for field in fields), paper["id"]
    outputs = {THESIS / "参考文献.md": markdown(papers),
               ROOT / "literature" / "references.bib": bibtex(papers)}
    for path, text in outputs.items():
        if args.check:
            if not path.is_file() or path.read_text() != text:
                parser.exit(1, f"Bibliography is out of sync: {path}\n")
        else:
            path.write_text(text)
    if args.docx:
        print(word_document(papers, json.loads(STYLE.read_text())))
    print("61 references are synchronized: 60 journal articles and the original ReAct conference paper.")


if __name__ == "__main__":
    main()
