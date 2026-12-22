#!/usr/bin/env python3
"""Check the research thread, numbered references, bibliography and generated text."""

import hashlib
import json
from pathlib import Path
import re

from sync_thesis import APPENDICES, CHAPTERS, DISPLAY_MATH, THESIS, generated, split_equation
from chapter5_evidence import REPORT as EVIDENCE_REPORT, audit as audit_evidence


def front_matter(abstract, contents):
    errors, counts = [], {}
    for label, separator in (("关键词", "，"), ("KEY WORDS", ",")):
        lines = re.findall(rf"^\*\*{label}\*\*[ \t　]+(.+)$", abstract, re.M)
        words = [s.strip() for s in lines[0].split(separator)] if len(lines) == 1 else []
        counts[label] = len(words)
        if not 3 <= len(words) <= 5 or not all(words) or len(set(words)) != len(words):
            errors.append(f"摘要.md: {label} requires 3–5 distinct keywords")
    if counts["关键词"] != counts["KEY WORDS"]:
        errors.append("摘要.md: Chinese and English keyword counts differ")
    entries = [line.strip() for line in contents.splitlines() if line.strip()]
    if (len(entries) < 2 or entries[0] != "# 目录" or not entries[1].startswith("## 第一章 ")
            or any(re.match(r"^[#*\- ]*(摘要|abstract)\b", line, re.I) for line in entries)):
        errors.append("目录.md: start with chapter 1 and exclude both abstracts")
    return counts, errors


def manuscript_equations(text, name, chapter):
    """Number display blocks as units, including multi-line aligned expressions."""
    numbers, errors = [], []
    for index, block in enumerate(DISPLAY_MATH.finditer(text), 1):
        expected = f"{chapter}-{index}" if chapter in APPENDICES else f"{chapter}.{index}"
        try:
            _, number = split_equation(block[1])
        except ValueError:
            number = None
        if number != expected:
            line = text.count("\n", 0, block.start()) + 1
            errors.append(f"{name}:{line}: expected one equation number ({expected})")
        else:
            numbers.append(expected)
    if text.count("$$") % 2:
        errors.append(f"{name}: unpaired display math delimiter")
    return numbers, errors


def manuscript_tables(lines, name):
    """Find tables by their header rows, so omitting a caption cannot hide a table."""
    tables, errors = [], []
    for n, line in enumerate(lines[:-1]):
        if not line.lstrip().startswith("|") or not re.fullmatch(
                r"\s*\|(?:\s*:?-+:?\s*\|)+\s*", lines[n+1]):
            continue
        previous = next((i for i in range(n-1, -1, -1) if lines[i].strip()), None)
        caption = re.fullmatch(r"表 ((?:\d+|[A-Z])\.\d+)\s+\S.*", lines[previous]) if previous is not None else None
        if caption:
            tables.append({"number": caption[1], "file": name, "line": previous+1})
        else:
            errors.append(f"{name}:{n+1}: table needs numbered caption")
    return tables, errors


def catalog_paths(catalog, deferred_files, errors):
    """Check each deferred PNG against its own Markdown file and the recorded image hash."""
    expected = set()
    for entry in catalog:
        path = "../python_test/figures/" + entry["id"] + ".png"
        if "deferred_to" not in entry:
            expected.add(path)
            continue
        target = entry["deferred_to"]
        if target not in deferred_files:
            errors.append(f"Unknown deferred figure destination: {target}")
            continue
        archive = THESIS.parent / target
        if not archive.is_file():
            errors.append(f"Missing deferred manuscript: {target}")
            continue
        sources = re.findall(r"^!\[[^\n]*?\]\(([^)]+)\)$", archive.read_text(), re.M)
        image = archive.parent / path
        if sources.count(path) != 1 or not image.is_file():
            errors.append(f"{target}: missing or duplicate deferred image {path}")
        elif hashlib.sha256(image.read_bytes()).hexdigest() != entry["png_sha256"]:
            errors.append(f"{target}: deferred image hash mismatch for {path}")
    return expected


def audit():
    counts, errors = front_matter((THESIS/"摘要.md").read_text(), (THESIS/"目录.md").read_text())
    units = {**dict(enumerate(CHAPTERS, 1)), **APPENDICES}
    chapter_text={name:(THESIS/name).read_text() for name in units.values()}
    sections={}
    for chapter,name in units.items():
        text = chapter_text[name]
        if chapter in APPENDICES and not re.match(rf"# 附录 {chapter}\s+\S", text):
            errors.append(f"{name}: missing appendix heading for {chapter}")
        for n,line in enumerate(text.splitlines(),1):
            match=re.match(r"#{2,3} ((?:\d+|[A-Z])(?:\.\d+)+)\s",line)
            if match:
                key=match[1]
                if key.split(".")[0] != str(chapter):
                    errors.append(f"{name}:{n}: section {key} belongs to another chapter or appendix")
                if key in sections: errors.append(f"Duplicate section {key}")
                sections[key]={"file":name,"line":n}
    figures=[]
    tables=[]
    visual_references=[]
    equations=[]
    equation_references=[]
    cross_references=0
    citations=set()
    for chapter,name in units.items():
        text = chapter_text[name]
        lines=text.splitlines()
        numbers, equation_errors = manuscript_equations(text, name, chapter)
        equations.extend(numbers)
        errors.extend(equation_errors)
        chapter_tables, table_errors = manuscript_tables(lines, name)
        tables.extend(chapter_tables)
        errors.extend(table_errors)
        for n,line in enumerate(lines):
            # Count explicit section references, not numbers within equations.
            for ref in re.findall(r"(?:第\s*|(?:见|按|如)\s*)((?:\d+|[A-Z])\.\d+(?:\.\d+)?)\s*节",line):
                cross_references+=1
                if ref not in sections: errors.append(f"{name}:{n+1}: missing section {ref}")
            for ref in re.findall(r"附录\s*([A-Z](?:\.\d+)*)",line):
                if ref not in APPENDICES and ref not in sections:
                    errors.append(f"{name}:{n+1}: missing appendix or section {ref}")
            image=re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)",line)
            if image:
                path=THESIS/image[2]
                if not path.is_file(): errors.append(f"{name}:{n+1}: missing image {image[2]}")
                following=next((x for x in lines[n+1:] if x.strip()),"")
                caption=re.match(r"图 ((?:\d+|[A-Z])\.\d+)\s",following)
                if not caption: errors.append(f"{name}:{n+1}: image needs numbered caption")
                else: figures.append({"number":caption[1],"path":image[2],"file":name})
            # Also collect old separators so a stale prose reference cannot disappear.
            visual_references.extend((kind,number,name,n+1) for kind,number in
                                     re.findall(r"(图|(?<!代)表)\s*((?:\d+|[A-Z])[.．–—－-]\d+)",line))
            equation_references.extend((number,name,n+1) for number in
                                       re.findall(r"式\s*（((?:\d+|[A-Z])[.．–—－-]\d+)）",line))
        prose=re.sub(r"`[^`]*`","",text)
        for group in re.findall(r"\[(\d+(?:\s*[,，–-]\s*\d+)*)\]",prose):
            for part in re.split("[,，]", group):
                if "–" in part or "-" in part:
                    start,end=map(int,re.split("[–-]",part))
                    citations.update(range(start,end+1))
                else:
                    citations.add(int(part))
    refs=(THESIS/"参考文献.md").read_text()
    numbers=[int(x) for x in re.findall(r"^\[(\d+)\]",refs,re.M)]
    if numbers!=list(range(1,len(numbers)+1)): errors.append("Bibliography numbers are not consecutive")
    if citations-set(numbers): errors.append(f"Unknown citations: {citations-set(numbers)}")
    if set(numbers)-citations: errors.append(f"Uncited references: {set(numbers)-citations}")
    first_appearances=[]
    for text in chapter_text.values():
        for group in re.findall(r"<sup>\[([\d,\s-]+)\]</sup>",text):
            for part in group.split(","):
                limits=part.split("-")
                values=range(int(limits[0]),int(limits[-1])+1)
                for number in values:
                    if number not in first_appearances:
                        first_appearances.append(number)
    if first_appearances!=numbers:
        errors.append("Superscript citations are not numbered by first appearance")
    records=json.loads((THESIS.parent/"literature/references.json").read_text())
    if len(records)!=61 or len({r["doi"].lower() for r in records})!=61:
        errors.append("Bibliography must contain 61 distinct DOI records")
    if sum(r["type"]=="journal-article" for r in records)!=60 or sum(r["type"]=="proceedings-article" for r in records)!=1:
        errors.append("Bibliography must retain 60 journal articles and the original ReAct conference paper")
    known={}
    for kind,entries in (("图",figures),("表",tables)):
        ids=[x["number"] for x in entries]
        known[kind]=set(ids)
        if len(known[kind])!=len(ids): errors.append(f"Duplicate {kind} numbers")
        for chapter,filename in units.items():
            actual=[x["number"] for x in entries if x["file"]==filename]
            expected=[f"{chapter}.{n}" for n in range(1,len(actual)+1)]
            if actual!=expected: errors.append(f"Nonconsecutive {kind} in chapter {chapter}: {actual}")
    for kind,number,name,line in visual_references:
        if number not in known[kind]: errors.append(f"{name}:{line}: missing {kind} {number}")
    for number,name,line in equation_references:
        if number not in equations: errors.append(f"{name}:{line}: missing equation {number}")

    intro,conclusion=chapter_text[CHAPTERS[0]],chapter_text[CHAPTERS[5]]
    summary = intro.partition("## 1.5 本章小结\n")[2].split("\n[^", 1)[0].strip()
    listed_chapters = re.findall(r"^第[一二三四五六]章", summary, re.M)
    if not summary or len(listed_chapters) > 1 or re.search(r"^(?:[（(]\d+[）)]|\d+[.、]|[-*] )", summary, re.M):
        errors.append("Section 1.5 should summarize the introduction in prose without a chapter list")
    if "通用" not in intro.partition("## 1.1 ")[0] or "可视化前端" not in intro.partition("## 1.1 ")[0]:
        errors.append("State the general optical control objective in the introduction")
    for name in CHAPTERS[1:5]:
        if not re.search(r"^## \d+\.\d+ 本章小结$", chapter_text[name], re.M):
            errors.append(f"{name}: missing summary")
    if "## 6.1 总结\n" not in conclusion or "## 6.2 展望\n" not in conclusion:
        errors.append("Chapter 6 should integrate findings before the outlook")
    if re.search(r"\bRQ\d+", "\n".join(chapter_text.values())):
        errors.append("Unexpected question label in manuscript")

    chains=[]
    try:
        evidence=audit_evidence()
        chains=evidence["chains"]
        if evidence!=json.loads(EVIDENCE_REPORT.read_text()):
            errors.append("Chapter 5 evidence ledger is out of sync")
    except (OSError, ValueError, KeyError) as exc:
        errors.append(f"Chapter 5 evidence: {exc}")

    findings = conclusion.partition("## 6.1 总结\n")[2].partition("## 6.2 ")[0]
    cited = set(re.findall(r"第 ([45]\.\d+(?:\.\d+)?) 节", findings))
    traceability = {}
    deferred_files = set()
    for row in chains:
        validation = row["verification_sections"]
        if row.get("status") == "deferred":
            deferred_files.add(row["deferred_to"])
            traceability[row["id"]] = {
                "design": row["design_sections"], "validation": validation, "conclusion": None,
                "status": "deferred", "deferred_to": row["deferred_to"],
                "archived_verification_sections": row["archived_verification_sections"]}
            continue
        if not validation or any(not any(section == ref or section.startswith(ref+".")
                                         for ref in cited) for section in validation):
            errors.append(f"Section 6.1 omits the findings for {row['id']}")
        traceability[row["id"]] = {"design": row["design_sections"], "validation": validation, "conclusion": "6.1"}
    for name,text in generated().items():
        if not (THESIS/name).is_file() or (THESIS/name).read_text()!=text: errors.append(f"Generated manuscript is stale: {name}")
    catalog=json.loads((THESIS.parent/"python_test/figures/catalog.json").read_text())
    expected = catalog_paths(catalog, deferred_files, errors)
    lab = json.loads((THESIS.parent/"python_test/lab_observations.json").read_text())
    expected.update(x["path"] for x in lab["images"])
    if {x["path"] for x in figures} != expected or len(figures) != len(expected):
        errors.append("Manuscript figure paths differ from the figure catalog")
    report={"passed":not errors,"chapters":len(CHAPTERS),"appendices":len(APPENDICES),"sections":len(sections),
      "keyword_counts":counts,"numbered_equations":len(equations),"equation_references":len(equation_references),
      "figures":figures,"figure_count":len(figures),"numbered_tables":len(tables),
      "visual_references":len(visual_references),"research_traceability":traceability,"bibliography_entries":len(numbers),
      "cited_references":sorted(citations),"explicit_section_references":cross_references,
      "chapter5_evidence_chains":len(chains),"errors":errors}
    return report


if __name__=="__main__":
    result=audit()
    output=THESIS.parent/"python_test/reports/paper_structure.json"
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="figures"},ensure_ascii=False,indent=2))
    raise SystemExit(0 if result["passed"] else 1)
