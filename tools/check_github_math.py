#!/usr/bin/env python3
"""Compare TeX in the thesis with GitHub's Markdown preview payload."""

import argparse
from difflib import SequenceMatcher
from html import unescape
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[1]
MANUSCRIPT = Path("毕业论文初稿")
REPO = "Mashiromaster/Thesis"
MATH = re.compile(r"\$\$([\s\S]*?)\$\$|(?<!\$)\$(?!\$)([^$\n]+?)\$(?!\$)")
RENDERER = re.compile(r"<math-renderer\b[^>]*>(.*?)</math-renderer>", re.S)
BLOCKED = re.compile(r"\\(?:operatorname|tag)(?![a-zA-Z])")


def normalize(tex):
    tex = tex.strip()
    if tex.startswith("$$"):
        # The Markdown rendering endpoint can insert empty lines around TeX.
        return "\n".join(line for line in tex.splitlines() if line.strip())
    return tex


def compare(source, html):
    locations = list(MATH.finditer(source))
    wanted = [normalize(match[0]) for match in locations]
    # The tag contains escaped HTML text, and GitHub can pre-escape < and > in TeX.
    actual = [normalize(unescape(unescape(match[1]))) for match in RENDERER.finditer(html)]
    errors = []
    for index, match in enumerate(locations):
        unsafe = BLOCKED.search(wanted[index])
        if unsafe:
            errors.append(f"line {source.count(chr(10), 0, match.start()) + 1}: "
                          f"unsafe for GitHub math layout: {unsafe[0]}")
    for op, first, end, actual_first, actual_end in SequenceMatcher(
        a=wanted, b=actual, autojunk=False
    ).get_opcodes():
        if op != "equal":
            line = source.count("\n", 0, locations[first].start()) + 1 if first < len(locations) else "EOF"
            errors.append(f"line {line}: preview {op}; {end-first} expected, "
                          f"{actual_end-actual_first} received (TeX differs or is absent)")
    return len(wanted), len(actual), errors


def git(*arguments):
    return subprocess.check_output(["git", "-C", str(ROOT), *arguments], text=True, encoding="utf-8", timeout=15)


def published_preview(ref, path):
    endpoint = f"repos/{REPO}/contents/{quote(path.as_posix())}?ref={ref}"
    return subprocess.check_output(["gh", "api", endpoint, "-H", "Accept: application/vnd.github.html+json"],
                                   text=True, encoding="utf-8", timeout=25)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    method = cli.add_mutually_exclusive_group(required=True)
    method.add_argument("--ref", help="Git commit already published to the thesis repository")
    method.add_argument("--html-stdin", action="store_true", help="read rendered HTML for one local file")
    cli.add_argument("--file", help="manuscript filename (default with --ref: all chapters and full text)")
    args = cli.parse_args()
    if args.file and (Path(args.file).name != args.file or not args.file.endswith(".md")):
        cli.error("--file must be a Markdown filename in the manuscript directory")
    if args.html_stdin and not args.file:
        cli.error("--html-stdin requires --file")
    if args.ref:
        ref = git("rev-parse", "--verify", "--end-of-options", f"{args.ref}^{{commit}}").strip()
        paths = [MANUSCRIPT / args.file] if args.file else [
            Path(name) for name in git("ls-tree", "-r", "--name-only", "-z", ref, "--", str(MANUSCRIPT)).split("\0")
            if name.endswith(".md") and (Path(name).name.startswith(("第", "附录")) or Path(name).name in ("全文.md", "摘要.md", "主要符号对照表.md"))
        ]
    else:
        paths = [MANUSCRIPT / args.file]
    if not paths:
        cli.error("found no manuscript files")
    failed = False
    for path in paths:
        source, preview = ((git("show", f"{ref}:{path.as_posix()}"), published_preview(ref, path))
                           if args.ref else ((ROOT / path).read_text(encoding="utf-8"), sys.stdin.read()))
        expected, actual, errors = compare(source, preview)
        print(f"{path.name}: {actual}/{expected} GitHub formulas, {len(errors)} differences")
        limit = 8
        for error in errors[:limit]:
            print(f"  {error}")
        if len(errors) > limit:
            print(f"  ... {len(errors)-limit} more")
        failed |= bool(errors)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
