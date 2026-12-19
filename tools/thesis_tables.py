"""Use one set of column measurements for editable Word tables and Markdown previews."""
from dataclasses import dataclass
from html import escape, unescape
import re

# The reference tables use a 12 pt body, 14.4 pt row pitch and a 1 em gutter.
# Word expresses line weights in eighths of a point.
OUTER_RULE = 1.5
HEADER_RULE = 1.0
TEXT_WIDTH = 158 * 72 / 25.4
TABLE = re.compile(r"^表 ((?:\d+|[A-Z])\.\d+) ([^\n]+)\n\n((?:\|[^\n]+\|\n)+)", re.M)
WRAPPER = re.compile(
    r'^<div align="center">\n<details>\n<summary><img src="tables/[^"\n]+\.svg" [^\n]*></summary>\n\n'
    r'(?P<table>表 [^\n]+\n\n(?:\|[^\n]+\|\n)+)\n</details>\n</div>$', re.M)
SUPERSCRIPT = str.maketrans("0123456789-+", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺")


def plain_tables(text):
    """Remove only the preview wrappers before passing the data to Pandoc."""
    return WRAPPER.sub(lambda m: m["table"].rstrip("\n"), text)


def cell_label(text):
    # Keep the actual TeX in Markdown and Word; use Unicode in the SVG.
    def scientific(m):
        return m[1] + "×10" + m[2].translate(SUPERSCRIPT)
    label = re.sub(r"\$([\d.]+)\\times10\^\{([-+]?\d+)\}\$", scientific, unescape(text))
    if "$" in label:
        raise ValueError(f"Unsupported formula in a table preview: {text}")
    return label


def ems(text):
    """Estimate a Song/Times line's advance in em, including math and CJK punctuation."""
    if re.fullmatch(r"[\d.]+×10[⁻⁺⁰¹²³⁴⁵⁶⁷⁸⁹]+", text):
        return 5.8  # Reserve space for Word's full math operator and exponent.
    widths = {" ": .25, ".": .25, ",": .25, "/": .28, "I": .34, "M": .89, "W": .95,
              "P": .56, "L": .62, "R": .67, "S": .56, "z": .45, "s": .39, "i": .28,
              "−": .58, "–": .5, "+": .58, "%": .84}
    return sum(widths.get(ch, .4 if ch in "⁻⁺⁰¹²³⁴⁵⁶⁷⁸⁹" else
                          .73 if ch.isascii() and ch.isupper() else .5 if ch.isascii() else 1)
               for ch in text)


@dataclass(frozen=True)
class DataTable:
    number: str
    title: str
    rows: tuple

    @property
    def path(self):
        return f"tables/{self.number}.svg"

    @property
    def caption(self):
        return f"表 {self.number}　{self.title}"

    def measure(self, available=TEXT_WIDTH):
        # Fit the widest cell of each column. Keep short tables at natural width.
        sizes = [max(map(ems, col)) for col in zip(*self.rows)]
        gaps = len(sizes) - 1
        for size in (12, 11):
            pad = min(size, (available - 1 - size*sum(sizes)) / gaps)
            if pad >= 0.7*size:
                break
        else:
            raise ValueError(f"Table {self.number} exceeds the text width. Check its longest labels.")
        # No leading inset in column one. The last column only needs a half gutter.
        widths = [size*x + pad for x in sizes]
        widths[0] -= pad/2
        widths[-1] -= pad/2
        return size, widths

    def svg(self):
        size, widths = self.measure()
        total = sum(widths)
        extent = max(total, 43+11*ems(self.title)) + 12
        left = (extent-total)/2
        step = size*1.2
        top = 30
        mid = top+step+7
        bottom = mid+step*(len(self.rows)-1)+7
        height = bottom+6
        out = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{round(extent*1.6)}" '
            f'height="{round(height*1.6)}" viewBox="0 0 {extent:.2f} {height:.2f}" '
            'role="img" aria-labelledby="caption">',
            f'<title id="caption">{escape(self.caption)}</title>',
            '<rect width="100%" height="100%" fill="white"/>',
            '<g fill="black" text-anchor="middle" font-family="Times New Roman, Times, '
            'Songti SC, SimSun, Noto Serif CJK SC, serif">',
            f'<text x="{extent/2:.2f}" y="16" font-size="11">{escape(self.caption)}</text>',
        ]
        for y, weight in [(top, OUTER_RULE), (mid, HEADER_RULE), (bottom, OUTER_RULE)]:
            out.append(f'<line x1="{left:.2f}" x2="{left+total:.2f}" y1="{y:.2f}" '
                       f'y2="{y:.2f}" stroke="black" stroke-width="{weight}"/>')
        for i, row in enumerate(self.rows):
            y = (top if not i else mid+(i-1)*step)+3.5+step/2+size*.34
            x = left
            out.append(f'<g font-size="{size}" transform="translate(0 {y:.2f})">')
            for j, (label, width) in enumerate(zip(row, widths)):
                align = ' text-anchor="start"' if not j else ''
                pos = x+width/2 if j else x
                out.append(f'<text x="{pos:.2f}"{align}>{escape(label)}</text>')
                x += width
            out.append('</g>')
        return '\n'.join(out+['</g>', '</svg>', ''])


def data_tables(markdown):
    for number, title, body in TABLE.findall(markdown):
        rows = tuple(tuple(cell_label(c.strip()) for c in line[1:-1].split('|'))
                     for i, line in enumerate(body.splitlines()) if i != 1)
        if len(rows) < 2 or len(rows[0]) < 2 or any(len(row) != len(rows[0]) for row in rows):
            raise ValueError(f"Inconsistent cells in table {number}")
        yield DataTable(number, title, rows)


def preview_tables(markdown):
    """Keep copyable GFM data beneath each three-rule preview, also in the chapter files."""
    previews = {}
    def wrap(match):
        spec, = data_tables(match[0])
        if spec.path in previews:
            raise ValueError(f"Duplicate table {spec.number}")
        previews[spec.path] = spec.svg()
        rows = match[3].splitlines()
        rows[1] = "| :--- |" + " :---: |"*(len(spec.rows[0])-1)
        return ('<div align="center">\n<details>\n'
                f'<summary><img src="{spec.path}" alt="{escape(spec.title)}" '
                'title="展开可复制的表格"></summary>\n\n'
                f'表 {spec.number} {spec.title}\n\n' + '\n'.join(rows) +
                '\n\n</details>\n</div>\n')
    return TABLE.sub(wrap, plain_tables(markdown)), previews
