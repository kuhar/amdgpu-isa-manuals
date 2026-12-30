"""Recover the text, geometry and reading order of AMD's Asciidoctor ISA PDFs."""

from __future__ import annotations

import html
import re
from collections import defaultdict
from dataclasses import dataclass, field, replace
from itertools import groupby

import pymupdf as pdf


# Prawn writes one text run per font, position and color. Do not use nearest
# words or inferred whitespace to separate cells. The pairs "Opcode Name" and
# "Bits Size" can be closer together than two words within a single cell.
@dataclass
class Run:
    text: str
    x: float
    end: float
    y: float
    font: str
    size: float
    color: int
    link: str = ""

    @property
    def bold(self):
        return "Bold" in self.font

    @property
    def mono(self):
        return "Mono" in self.font


@dataclass
class Line:
    runs: list[Run]

    @property
    def base(self):
        return max(self.runs, key=lambda r: r.size)

    @property
    def y(self):
        return self.base.y

    @property
    def text(self):
        return "".join(r.text for r in self.runs)

    @property
    def bold(self):
        return all(r.bold for r in self.runs if r.text.strip())

    @property
    def mono(self):
        return self.base.mono


@dataclass
class Cell:
    rect: tuple
    runs: list[Run] = field(default_factory=list)
    children: list[Cell] = field(default_factory=list)
    rows: int = 1
    cols: int = 1
    anchor: str = ""

    @property
    def text(self):
        return "".join(r.text for r in self.runs).strip()


@dataclass
class Grid:
    rows: list[list[Cell]]
    columns: list[float]
    repeated_headers: int = 0

    @property
    def header(self):
        runs = [r for c in self.rows[0] for r in c.runs if r.text.strip()]
        if self.rows[0][0].text in ("Opcode", "Opcode #", "S0 binary", "Bit", "Value", "Encoding"):
            return True
        return bool(runs) and all(r.bold or r.font.startswith("mplus") for r in runs)

    @property
    def simple(self):
        return self.header and all(
            not c.children and c.cols == c.rows == 1 for row in self.rows for c in row
        )


@dataclass
class Block:
    page: int
    top: float
    bottom: float
    kind: str
    lines: list[Line] = field(default_factory=list)
    grid: Grid | None = None
    label: str = ""
    anchors: list[str] = field(default_factory=list)
    continues: bool = False
    quote: bool = False


def same(a, b):
    return abs(a - b) < 0.05


def lines_of(runs):
    """Group inline font changes, including displaced superscripts/subscripts."""
    lines = []
    for r in runs:
        if not lines or abs(lines[-1].y - r.y) > max(lines[-1].base.size, r.size) * 0.52:
            lines.append(Line([]))
        parts = lines[-1].runs
        if (
            parts
            and r.x - parts[-1].end > r.size * 0.16
            and not parts[-1].text.endswith(" ")
            and not r.text.startswith(" ")
        ):
            parts.append(Run(" ", parts[-1].end, r.x, r.y, r.font, r.size, r.color))
        parts.append(r)
    return lines


def read_runs(page, links):
    for s in page.get_texttrace():
        x, y = s["chars"][0][2]
        # The earliest footers are at 770.7, but two RDNA2 cells extend
        # below the ordinary bottom margin, as far as 763.2.
        if not 48 <= y < 768:
            continue
        red, green, blue = (round(n * 255) for n in s["color"])
        color = red << 16 | green << 8 | blue
        if color == 0xFFFFFF:  # invisible production stamp
            continue
        text = "".join(chr(c[0]) for c in s["chars"]).replace("\xa0", " ")
        end = s["bbox"][2]
        point = ((x + end) / 2, y - s["size"] * 0.3)
        link = next((target for rect, target in links if point in rect), "")
        yield Run(text, x, end, y, s["font"], s["size"], color, link)


def axes(values):
    points = []
    for v in sorted(values):
        if not points or not same(v, points[-1]):
            points.append(v)
    return points


def index(points, value):
    return next(i for i, v in enumerate(points) if same(v, value))


def make_grid(cells):
    """Map painted rectangles to shared row/column boundaries and validate coverage."""
    xs = axes(x for c in cells for x in c.rect[::2])
    ys = axes(y for c in cells for y in c.rect[1::2])
    rows = [[] for _ in ys[1:]]
    occupied = set()
    for c in sorted(cells, key=lambda cell: cell.rect[0]):
        x0, y0, x1, y1 = c.rect
        j, i = index(xs, x0), index(ys, y0)
        c.cols, c.rows = index(xs, x1) - j, index(ys, y1) - i
        for y in range(i, i + c.rows):
            for x in range(j, j + c.cols):
                if (x, y) in occupied:
                    raise ValueError(f"overlapping cell at {c.rect}")
                occupied.add((x, y))
        rows[i].append(c)
    if len(occupied) != (len(xs) - 1) * len(rows):
        raise ValueError(f"incomplete grid at {cells[0].rect}")
    return Grid(rows, xs)


def grids(cells):
    # Some cells contain a second table, notably CDNA5 Tables 66 and 67.
    # Prawn paints the parent rectangle before its children.
    outer = []
    for i, c in enumerate(cells):
        x0, y0, x1, y1 = c.rect
        for parent in reversed(cells[:i]):
            a, b, u, v = parent.rect
            if a < x0 and b < y0 and u > x1 and v > y1:
                parent.children.append(c)
                break
        else:
            outer.append(c)
    group = []
    bottom = -1
    for c in sorted(outer, key=lambda c: c.rect[1]):
        if group and c.rect[1] > bottom + 0.05:
            yield group[0].rect[1], bottom, make_grid(group)
            group = []
        group.append(c)
        bottom = max(bottom, c.rect[3])
    if group:
        yield group[0].rect[1], bottom, make_grid(group)


def is_cell(rect, cells):
    x, y, u, v = rect
    # Inline highlights have exactly the height of the font box, without
    # cell padding (body, table and subscript text respectively).
    if any(same(v - y, h) for h in (12.53, 11.277, 6.57)):
        return False
    # Prawn also paints a placeholder over each occupied part of a span.
    # A true nested grid has padding on all four sides.
    for c in reversed(cells):
        a, b, r, s = c.rect
        if a <= x + 0.05 and b <= y + 0.05 and r >= u - 0.05 and s >= v - 0.05:
            return not any(same(j, k) for j, k in zip(rect, c.rect))
    return True


def navigation(doc, family):
    """Keep the original page-N-i IDs, in order of first reference."""
    destinations = defaultdict(list)
    if family in ("rdna3", "rdna3.5"):
        # Marker allocated a spare ID for Global Data Share before Device Memory.
        destinations[15].append(515.0)
    links = defaultdict(list)
    for page in doc:
        for link in page.get_links():
            if link["kind"] == pdf.LINK_URI:
                target = link["uri"]
            elif "page" in link:
                n, y = link["page"], link["to"].y
                if link["kind"] == pdf.LINK_NAMED:
                    y = page.rect.height - y
                points = destinations[n]
                if not any(same(p, y) for p in points):
                    points.append(y)
                target = f"#page-{n}-{index(points, y)}"
            else:
                # A few labels point to undefined names even in the source.
                # Retain the printed text instead of inventing an address.
                continue
            links[page.number].append((link["from"], target))
    return links, destinations


def read_contents(page, links):
    entries = []
    for line in lines_of(list(read_runs(page, links))):
        parts = [r for r in line.runs if r.link and r.text.strip()]
        if not parts:
            if line.text.strip() != "Contents":
                raise ValueError(f"unlinked contents line {line.text!r}")
            continue
        if len(parts) < 2 or not parts[-1].text.isdigit():
            raise ValueError(f"incomplete contents entry {line.text!r}")
        title = "".join(p.text for p in parts[:-1]).strip()
        entries.append((title, parts[0].link, parts[-1].text))
    return entries


def read_page(page, links, destinations, image_file):
    """Assign each glyph run to its innermost cell, code box or prose block."""
    n = page.number
    cells, boxes, dashed = [], [], []
    dividers = []
    for drawing in page.get_cdrawings():
        rect = drawing["rect"]
        if drawing["type"] == "f" and drawing["items"][0][0] == "re":
            if is_cell(rect, cells):
                cells.append(Cell(rect))
        elif drawing["type"] == "fs" and same(drawing["fill"][0] * 255, 245):
            boxes.append(Cell(rect))
        elif drawing.get("dashes", "[] 0") != "[] 0":
            dashed.append(rect[1])
        elif (
            drawing["type"] == "s" and rect[0] == rect[2] and round(drawing["color"][0], 2) == 0.93
        ):
            dividers.append(rect)
    loose, icons = [], []
    regions = list(reversed(cells)) + boxes
    for r in read_runs(page, links):
        if r.font.startswith("FontAwesome"):
            icons.append(r)
            continue
        for c in regions:
            x0, y0, x1, y1 = c.rect
            if x0 <= r.x < x1 and y0 < r.y <= y1:
                c.runs.append(r)
                break
        else:
            loose.append(r)

    blocks = []
    for top, bottom, grid in grids(cells):
        if len(grid.rows) == 1 and len(grid.rows[0]) == 2:
            a, b = grid.rows[0]
            if a.runs and a.runs[0].color == 0xDD0330 and b.text.isdigit():
                blocks.append(Block(n, top, bottom, "instruction", label=f"{a.text} {b.text}"))
                continue
        blocks.append(Block(n, top, bottom, "table", grid=grid))
    for box in boxes:
        if not box.runs:  # listing inside a table cell
            continue
        _, top, _, bottom = box.rect
        blocks.append(
            Block(
                n,
                top,
                bottom,
                "code",
                lines_of(box.runs),
                continues=any(same(bottom, y) for y in dashed),
            )
        )
    if n >= 3 and any(what == "fill-image" and rect[1] > 48 for what, rect in page.get_bboxlog()):
        for image in page.get_image_info(xrefs=True):
            _, top, _, bottom = image["bbox"]
            if top > 48:
                blocks.append(Block(n, top, bottom, "image", label=image_file(n, image)))

    for line in lines_of(loose):
        if not line.text.strip():
            continue
        r = line.base
        kind = "prose"
        if r.color == 0xDD0330:
            kind = "heading"
        elif line.text.strip() in ("Specification Agreement", "DISCLAIMER"):
            kind = "front-heading"
        elif line.bold:
            kind = "label"
        elif re.match(r"^(Table|Figure) \d+\.", line.text):
            kind = "caption"
        elif r.text in ("•", "◦", "▪") or re.fullmatch(r"\d+\.", r.text):
            kind = "list"
        elif n <= 2 and (item := re.match(r"([1-9]\.) (.*)", r.text)):
            # CDNA3/4 set the agreement number in the same text run. A
            # wrapped year (e.g. "2009.") still belongs to the preceding item.
            kind = "list"
            line.runs[:1] = [replace(r, text=item[1]), replace(r, text=item[2])]
        blocks.append(Block(n, line.y - r.size, line.y, kind, [line]))
    blocks.sort(key=lambda b: b.top)
    # Group paragraphs and soft-wrapped headings before attaching destinations.
    paragraphs = []
    for b in blocks:
        if paragraphs and wraps(paragraphs[-1], b):
            paragraphs[-1].lines.extend(b.lines)
            paragraphs[-1].bottom = b.bottom
        else:
            paragraphs.append(b)
    for x, top, _, bottom in dividers:
        quoted = [b for b in paragraphs if b.lines and top <= b.lines[0].y <= bottom]
        icon = next((r for r in icons if r.x < x and top <= r.y <= bottom), None)
        if icon:
            (target,) = quoted
            target.kind = "callout"
            target.label = {"\uf05a": "NOTE", "\uf12a": "WARNING", "\uf06a": "IMPORTANT"}[icon.text]
            icons.remove(icon)
        else:
            for b in quoted:
                b.quote = True
    if icons:
        raise ValueError(f"unmatched callout on PDF page {n + 1}")
    for i, y in enumerate(destinations):
        target = next(b for b in paragraphs if b.bottom > y)
        anchor = f"page-{n}-{i}"
        if target.grid and target.top + 0.05 < y:
            # Body links can point just above a row, e.g. DEALLOC_VGPRS.
            cell = next(row[0] for row in target.grid.rows if row[0].rect[1] >= y - 0.05)
            cell.anchor = anchor
        else:
            target.anchors.append(anchor)
    return paragraphs


def wraps(prev, b):
    if prev.kind not in ("heading", "prose", "list", "label", "caption"):
        return False
    if b.kind not in (prev.kind, "prose") or b.kind == "list":
        return False
    a, z = prev.lines[-1], b.lines[0]
    if prev.kind != "list" and abs(a.base.size - z.base.size) > 0.1:
        return False
    if prev.kind == "heading":
        return b.kind == "heading" and z.y - a.y < z.base.size * 1.5
    if prev.kind == "label" and b.kind == "prose":
        return False
    # Agreement paragraphs use the same baseline step as larger body text.
    limit = 15.1 if b.page <= 2 else z.base.size * 1.42
    return z.y - a.y < limit


def join_pages(blocks, new):
    """Append one page, merging a continuation with its preceding block."""
    if blocks and new and not new[0].anchors:
        last, first = blocks[-1], new[0]
        if last.kind == first.kind == "table":
            a, b = last.grid, first.grid
            if len(a.columns) == len(b.columns) and all(
                same(x, y) for x, y in zip(a.columns, b.columns)
            ):

                def keys(row):
                    return [(c.text, c.cols, c.rows) for c in row]

                if a.header and b.header and keys(a.rows[0]) == keys(b.rows[0]):
                    a.repeated_headers += 1
                    a.rows.extend(b.rows[1:])
                    new.pop(0)
                elif not b.header:
                    a.rows.extend(b.rows)
                    new.pop(0)
        elif last.kind == first.kind == "code" and last.continues:
            last.lines.extend(first.lines)
            last.continues = first.continues
            new.pop(0)
        elif last.kind in ("prose", "list", "callout") and first.kind == "prose":
            a, b = last.lines[-1], first.lines[0]
            if last.kind == "list" and len(last.lines) == len(a.runs) == 1:
                # CDNA4 leaves a bullet alone at the bottom of a page.
                b.runs.insert(0, replace(a.runs[0], y=b.y))
                last.lines = first.lines
                new.pop(0)
            elif (
                last.quote == first.quote
                and same(a.base.size, b.base.size)
                and first.top < 55
                and a.runs[-1].end > 465
                and not a.text.endswith((".", ":", "?", "!"))
                and not re.match(r"[A-Z][a-z]+ ", b.text)
            ):
                last.lines.extend(first.lines)
                new.pop(0)
    blocks.extend(new)


def literal(s, raw_html=False):
    if raw_html:
        return html.escape(s, quote=False)
    # Keep names like S_ADD_U32 searchable. Only free-standing underscores
    # can introduce emphasis. Protect <OP>, asterisks, pipes and backslashes.
    s = re.sub(r"([\\*`|~]|(?<!\w)_|_(?!\w))", r"\\\1", s)
    s = re.sub(r"<(?=[!/A-Za-z?])", "&lt;", s)
    return re.sub(r"\](?=\()", r"\\]", s)


def inline_code(s, raw_html=False, cell=False):
    if raw_html:
        return "<code>" + html.escape(s, quote=False) + "</code>"
    if cell:
        s = s.replace("|", r"\|")
    fence = "`" * (1 + max(map(len, re.findall("`+", s)), default=0))
    if s.startswith("`") or s.endswith("`"):
        s = " " + s + " "
    return fence + s + fence


def wrap_separator(a, b, right=None):
    """Return the space, if any, needed at a reflowed line break."""
    t, u = a.text.rstrip(), b.text.lstrip()
    if not t or not u:
        return " "
    # A suspended hyphen, e.g. "8- and 16-bit", needs a space.
    if t.endswith("-") and u.startswith(("and ", "or ")):
        return " "
    if (
        re.search(r"[\w)]-$", t)
        and u[0].isalnum()
        or t.endswith(("_", "[", "+/-"))
        and (u[0].isalnum() or u.startswith(("<", "{")))
        or (u == ">" and "<" in t)
        or u.startswith("]")
        or (right is not None and u.startswith("_"))
    ):
        return ""
    if a.runs[-1].link.startswith("http") and a.runs[-1].link == b.runs[0].link:
        return ""  # printed URLs wrap at punctuation
    # A long field name can break anywhere, even in the middle of _F32.
    # Never glue two separate complete mnemonics in a list.
    if right is not None and right - a.runs[-1].end < 11:
        if (
            re.fullmatch(r"[\w.*{},]+", t)
            and "_" in t
            and re.match(r"^[\w,}]", u)
            and not re.match(r"^(S|V|DS|BUFFER|GLOBAL|IMAGE|STORE|FLAT|TBUFFER|SCRATCH)_", u)
        ):
            return ""
        if t.isalpha() and re.fullmatch(r"[A-Za-z]\d?", u) or (t, u) == ("M0/in", "line-"):
            return ""
    return " "


def style(r, line, emphasize):
    # A small monospace run on the same baseline is inline code.
    if r.size < line.base.size * 0.75 and not same(r.y, line.y):
        return "sup" if r.y < line.y else "sub"
    if r.mono:
        return "code"
    if emphasize and r.bold:
        return "strong"
    if emphasize and ("-It" in r.font or "Italic" in r.font):
        return "em"
    return ""


def inline(lines, raw_html=False, cell=False, emphasize=True, right=None):
    parts = []
    for i, line in enumerate(lines):
        if i:
            space = wrap_separator(lines[i - 1], line, right)
            if space:
                parts.append((parts[-1][0], space))
        for r in line.runs:
            parts.append(((style(r, line, emphasize), r.link), r.text))
    out = []
    for (tag, link), group in groupby(parts, key=lambda item: item[0]):
        text = "".join(t for _, t in group)
        body = text.strip()
        if not body:
            out.append(text)
            continue
        if tag == "code":
            s = inline_code(body, raw_html, cell)
        else:
            s = literal(body, raw_html)
            if tag:
                s = f"<{tag}>{s}</{tag}>"
        if link:
            if raw_html:
                s = f'<a href="{html.escape(link)}">{s}</a>'
            else:
                s = f"[{s}]({link})"
        out.append((" " if text[0].isspace() else "") + s + (" " if text[-1].isspace() else ""))
    return "".join(out).strip()


def code_text(lines):
    text = []
    for i, line in enumerate(lines):
        if i:
            gap = line.y - lines[i - 1].y
            # On continuation pages the first baseline is normally at
            # y=59.19. A blank line pushes it down another 10.35 pt.
            if gap > 2.3 * line.base.size or (gap < 0 and line.y > 64):
                text.append("")
        text.append(line.text.rstrip())
    return "\n".join(text).strip("\n")


def cell_text(c, raw_html, header):
    lines = lines_of(c.runs)
    if c.children:
        # Put nested grids between any preceding and following prose.
        parts = []
        for top, bottom, grid in grids(c.children):
            before = [line for line in lines if line.y < top]
            lines = [line for line in lines if line.y >= top]
            parts.append(cell_lines(before, c, True, header))
            parts.append(render_grid(grid, nested=True))
        parts.append(cell_lines(lines, c, True, header))
        return "\n".join(s for s in parts if s)
    return cell_lines(lines, c, raw_html, header)


def fits(word, line, right):
    """Could the next word easily have fit on this printed line?"""
    return right - line.runs[-1].end > 6 + len(word) * line.base.size * 0.65


def soft_break(a, b, right, header):
    t, u = a.text.strip(), b.text.strip()
    if not t or not u or t.endswith("--"):
        return False
    if a.mono or b.mono:
        # A few instruction lists use mono even for a single long name.
        if re.fullmatch(r"V_\w*\{[\w, ]*", t) and re.fullmatch(r"[\w, ]*\}\w*", u):
            return True
        return (
            re.fullmatch(r"V_[A-Za-z0-9_,{}]+", t + u)
            and not u.startswith("V_")
            and wrap_separator(a, b, right) == ""
        )
    if wrap_separator(a, b, right) == "" or t.endswith(" or"):
        return True
    if not fits(u.split()[0], a, right):
        if header and (t + " " + u).replace(" ", "").isalpha():
            return True
        if " " in t and u[0].islower() and not t.endswith((".", ":", ";")):
            return True
    return False


def cell_lines(lines, cell, raw_html, header):
    parts = []
    right = cell.rect[2]
    i = 0
    while i < len(lines):
        line = lines[i]
        if i:
            gap = line.y - lines[i - 1].y
            parts.append("<br><br>" if gap > 2.3 * line.base.size else "<br>")
        j = i + 1
        while (
            j < len(lines)
            and lines[j].y - lines[j - 1].y < 2.3 * line.base.size
            and soft_break(lines[j - 1], lines[j], right, header)
        ):
            j += 1
        if line.mono and line.text.strip():
            # Keep leading spaces visible inside proportional HTML table cells.
            indent = len(line.text) - len(line.text.lstrip())
            value = "".join(row.text for row in lines[i:j]).strip()
            parts.append(inline_code("\xa0" * indent + value, raw_html, cell=True))
        else:
            parts.append(inline(lines[i:j], raw_html, cell=True, emphasize=not header, right=right))
        i = j
    return "".join(parts)


def layout_rows(grid):
    rows = grid.rows
    # Opcode tables often have a narrow empty spacer between the two lists.
    if rows[0][0].text in ("Opcode #", "0") and all(
        len(r) == 5 and not r[2].text and not r[2].children for r in rows
    ):
        rows = [r[:2] + r[3:] for r in rows]
    if [c.text for c in rows[0]] != ["Field Name", "Bits", "Format or Description"]:
        return rows
    # The source places whole enumerations in a single cell. HTML can wrap
    # the longer values independently, silently shifting the correspondence.
    # Use real subrows for aligned value/description pairs.
    result = []
    for row in rows:
        if len(row) == 3 and all(c.cols == c.rows == 1 for c in row):
            name, bits, desc = row
            a, b = lines_of(bits.runs), lines_of(desc.runs)
            if len(a) > 1 and len(a) == len(b) and all(abs(x.y - y.y) < 2 for x, y in zip(a, b)):
                name = replace(name, rows=len(a))
                # The SOPK SDST range in both Vega editions starts at the
                # end of the preceding line. Keep its digits together.
                if (a[0].text, a[1].text) == ("[22:16] 0 -", "101"):
                    a[0] = Line([replace(a[0].base, text="[22:16]")])
                    a[1] = Line([replace(a[1].base, text="0 - 101")])
                for i, (x, y) in enumerate(zip(a, b)):
                    pair = [Cell(bits.rect, x.runs), Cell(desc.rect, y.runs)]
                    result.append([name, *pair] if i == 0 else pair)
                continue
        result.append(row)
    return result


def render_grid(grid, nested=False):
    rows = layout_rows(grid)
    grid = Grid(rows, grid.columns)
    header = grid.header
    opcode = rows[0][0].text in ("Opcode", "Opcode #")

    def contents(c, col, raw_html, heading):
        anchor = f'<span id="{c.anchor}"></span>' if c.anchor else ""
        if opcode and rows[0][col].text == "Name" and re.fullmatch(r"[A-Z][A-Z0-9_]+", c.text):
            # The table binds a single mnemonic to an opcode. Even a
            # suffix like S_OR_USER can be part of a wrapped name.
            return anchor + literal(c.text, raw_html)
        return anchor + cell_text(c, raw_html, heading)

    if not nested and grid.simple:
        table = []
        for i, row in enumerate(rows):
            table.append(
                "| " + " | ".join(contents(c, j, False, i == 0) for j, c in enumerate(row)) + " |"
            )
            if i == 0:
                table.append("|" + "---|" * len(row))
        return "\n".join(table)
    out = ["<table>"]
    for i, row in enumerate(rows):
        tag = "th" if header and i == 0 else "td"
        cells = []
        for j, c in enumerate(row):
            attrs = ""
            if c.rows > 1:
                attrs += f' rowspan="{c.rows}"'
            if c.cols > 1:
                attrs += f' colspan="{c.cols}"'
            cells.append(f"<{tag}{attrs}>{contents(c, j, True, tag == 'th')}</{tag}>")
        out.append("<tr>" + "".join(cells) + "</tr>")
    out.append("</table>")
    return "\n".join(out)


def heading_level(b):
    if b.page == 0:
        return 1
    r = b.lines[0].base
    sizes = (23, 19, 14, 11, 9) if "Liberation" in r.font else (22, 18, 15, 14, 12)
    return 2 + sizes.index(r.size)


def listing(lines):
    code = code_text(lines)
    if "\n" not in code and len(code) <= 100 and "//" not in code and code == code.strip():
        return inline_code(code)
    return "```text\n" + code + "\n```"


def prose(lines, quoted=False):
    first = lines[0].text.strip()
    # Some algorithms use the proportional body font. Keep comments and
    # control flow on their printed lines, just as in the shaded listings.
    if quoted and re.match(r"(?:if \(|S_WAITCNT |Op_sel\[|Vs = |row=|doSwap = )", first):
        return listing(lines)
    if first.startswith("} else") or (
        len(lines) > 1
        and all(re.match(r"[A-Z_]+ *=([^=]|$)", line.text) for line in lines)
        and all(not r.link and same(r.y, line.y) for line in lines for r in line.runs)
    ):
        return listing(lines)
    right = 540 if "Liberation" in lines[0].base.font else 554.4
    if quoted:
        right -= 14
    chunks = []
    for line in lines:
        text = line.text.strip()
        if not text:
            continue
        if chunks and not line.text.startswith("  "):
            prev = chunks[-1][-1]
            if not fits(text.split()[0], prev, right) or wrap_separator(prev, line) == "":
                chunks[-1].append(line)
                continue
        chunks.append([line])
    parts = []
    for chunk in chunks:
        text = chunk[0].text.strip()
        if (
            len(chunk) == 1
            and re.match(
                r"[\w.#\[\]:/]+ += |(?:SWAP|REVERSE|BCAST)X\d+ *:"
                r"|[AB]: flat_load_|bar\.(?:arrive|wait)\(",
                text,
            )
            and all(not r.link and r.size >= chunk[0].base.size * 0.75 for r in chunk[0].runs)
        ):
            parts.append(inline_code(text))
        else:
            parts.append(inline(chunk))
    return "<br>".join(parts)


def render_block(b, section_level):
    ids = "".join(f'<span id="{anchor}"></span>' for anchor in b.anchors)
    if b.kind == "heading":
        return "#" * section_level + " " + ids + inline(b.lines, emphasize=False)
    if b.kind == "front-heading":
        return "## " + inline(b.lines, emphasize=False)
    if b.kind == "instruction":
        return "#" * min(6, section_level + 1) + " " + ids + literal(b.label)
    if b.kind == "label":
        label = inline(b.lines, emphasize=False)
        if label in ("Expression", "Notes"):
            return "#" * min(6, section_level + 2) + " " + ids + label
        return ids + "**" + label + "**"
    if b.kind == "caption":
        return ids + "*" + inline(b.lines, emphasize=False) + "*"
    if b.kind == "list":
        line = b.lines[0]
        marker = line.runs[0].text
        # A child list must clear both "-" and "1." plus the following space.
        indent = {"•": "", "◦": "   ", "▪": "      "}.get(marker, "")
        mark = marker if marker.endswith(".") else "-"
        content = [Line(line.runs[1:]), *b.lines[1:]]
        body = inline(content) if b.page <= 2 else prose(content)
        return indent + mark + " " + ids + body
    if b.kind == "callout":
        return f"> [!{b.label}]\n> " + ids + inline(b.lines)
    if b.kind == "prose":
        if b.page <= 2 and b.lines[0].runs[0].x < 200:
            return ids + inline(b.lines)
        return ids + prose(b.lines, b.quote)
    if ids:
        ids += "\n\n"
    if b.kind == "code":
        return ids + listing(b.lines)
    if b.kind == "table":
        return ids + render_grid(b.grid)
    if b.kind in ("image", "contents"):
        return ids + b.label
    raise ValueError(b.kind)


def read(doc, family, image_file):
    links, destinations = navigation(doc, family)
    preface = next(n - 1 for _, title, n in doc.get_toc() if title == "Preface")
    toc = []
    blocks = []
    for p in doc:
        n = p.number
        if 3 <= n < preface:
            toc.extend(read_contents(p, links[n]))
            if n + 1 == preface:
                lines = ["## Contents", "", "| Section | Page |", "|---|---:|"]
                lines.extend(
                    f"| [{literal(title)}]({link}) | {number} |" for title, link, number in toc
                )
                blocks.append(Block(3, 0, 0, "contents", label="\n".join(lines)))
            continue
        new = read_page(p, links[n], destinations[n], image_file)
        join_pages(blocks, new)
    if len(toc) != len([n for _, title, n in doc.get_toc() if n > preface]):
        raise ValueError("PDF outline and printed contents differ")
    return blocks


def convert(doc: pdf.Document, family: str, alt: dict[str, str]) -> tuple[str, dict[str, bytes]]:
    """Return the rendered manual and lossless figures relative to its assets directory."""
    assets = {}
    by_digest = {}

    def image_file(page, image):
        digest = image["digest"].hex()
        if digest not in by_digest:
            name = f"page-{page + 1}-{len(assets) + 1}.png"
            assets[name] = pdf.Pixmap(doc, image["xref"]).tobytes("png")
            by_digest[digest] = name
        return f"![{alt[digest[:12]]}](assets/{by_digest[digest]})"

    blocks = read(doc, family, image_file)
    out = []
    section_level = 1
    prev = ""
    indent = ""
    list_x = None
    for b in blocks:
        if b.kind == "heading":
            section_level = heading_level(b)
        if out and not (prev == b.kind == "list"):
            out.append("")
        text = render_block(b, section_level)
        if b.kind == "list":
            indent = " " * (len(text) - len(text.lstrip()) + len(text.split()[0]) + 1)
            list_x = next(r.x for r in b.lines[0].runs[1:] if r.text.strip())
        elif (
            list_x is not None
            and b.kind in ("prose", "label")
            and same(b.lines[0].runs[0].x, list_x)
        ):
            text = indent + text
        else:
            list_x = None
        if b.quote:
            text = "\n".join(("> " + line).rstrip() for line in text.splitlines())
        out.append(text)
        prev = b.kind
    return "\n".join(out).strip() + "\n", assets
