#!/usr/bin/env python3
"""Synchronize the chapter-derived contents page and complete manuscript."""

import argparse
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
THESIS=ROOT/"毕业论文初稿"
CHAPTERS=["第一章_绪论.md","第二章_硬件架构与数字控制实现.md","第三章_上位机软件设计.md","第四章_Agent辅助设计系统.md","第五章_实验设计与验证.md","第六章_总结与展望.md"]
APPENDICES={"A":"附录A_PDH反射光场与同步解调.md","B":"附录B_板级与光学性能测量方案.md"}


DISPLAY_MATH = re.compile(r"\$\$(.*?)\$\$", re.S)
EQUATION_LABEL = re.compile(r"\\qquad\\text\{\((\d+\.\d+|[A-Z]-\d+)\)\}")


def split_equation(body):
    """Separate the GitHub-safe final number line from the editable equation."""
    content, _, label = body.rstrip().rpartition("\n")
    match = EQUATION_LABEL.fullmatch(label)
    if not match or not content.strip() or EQUATION_LABEL.search(content) or r"\tag" in content:
        raise ValueError("Expected one trailing equation number")
    return content, match[1]


def generated():
    toc=["# 目录",""]
    body=[*CHAPTERS,"参考文献.md",*APPENDICES.values(),"致谢.md"]
    for file in body:
        for line in (THESIS/file).read_text().splitlines():
            if line.startswith("# "):
                toc += ["## "+line[2:],""]
            elif line.startswith("## "):
                toc.append("- "+line[3:])
            elif line.startswith("### "):
                toc.append("  - "+line[4:])
        if toc[-1]:
            toc.append("")
    contents="\n".join(toc)
    parts=["摘要.md","目录.md","主要符号对照表.md",*body]
    full="# 基于 FPGA 的智能微纳光学控制系统\n\n"+"\n\n".join((contents if p=="目录.md" else (THESIS/p).read_text()).strip() for p in parts)+"\n"
    return {"目录.md":contents,"全文.md":full}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true")
    args=parser.parse_args()
    stale=[]
    for name,text in generated().items():
        path=THESIS/name
        if path.read_text()!=text:
            if args.check: stale.append(name)
            else: path.write_text(text)
    if stale: parser.exit(1,"Out of sync: "+", ".join(stale)+"\n")
    print("Contents and complete manuscript are synchronized.")


if __name__=="__main__": main()
