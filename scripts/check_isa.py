#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf==1.28.2", "cmarkgfm==2025.10.22", "lxml==6.2.1"]
# ///
"""Compare visible ISA PDF text and table structure with rendered Markdown."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import cmarkgfm
import isa
import lxml.html
import pymupdf
import regenerate


def html(md):
    rendered = cmarkgfm.github_flavored_markdown_to_html(
        md, options=cmarkgfm.Options.CMARK_OPT_UNSAFE
    )
    return lxml.html.fragment_fromstring(rendered, create_parent=True)


def compact(s):
    return "".join(s.split())


def visible(doc):
    """Census independent of cell assignment, texttrace and Markdown escaping."""
    chars = Counter()
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    for page in doc:
        for block in page.get_text("dict", flags=flags)["blocks"]:
            for line in block["lines"]:
                for span in line["spans"]:
                    # Exclude running matter, invisible stamps, contents leaders and icons.
                    if (
                        48 <= span["origin"][1] < 768
                        and span["color"] not in (0xFFFFFF, 0xA9A9A9)
                        and "Awesome" not in span["font"]
                    ):
                        chars.update(compact(span["text"]))
    return chars


def compare_table(grid, element):
    """Compare unescaped text and spans at each cell, including nested grids."""
    rows = element.xpath("./thead/tr | ./tbody/tr | ./tr")
    for expected, row in zip(isa.layout_rows(grid), rows, strict=True):
        for cell, td in zip(expected, row, strict=True):
            shape = (int(td.get("rowspan", 1)), int(td.get("colspan", 1)))
            if shape != (cell.rows, cell.cols):
                raise ValueError(f"span mismatch at {cell.text[:60]}")
            lines = isa.lines_of(cell.runs)
            pieces = []
            children = zip(isa.grids(cell.children), td.xpath("./table"), strict=True)
            for (top, _, nested), child in children:
                pieces.extend(line.text for line in lines if line.y < top)
                lines = [line for line in lines if line.y >= top]
                pieces.extend(compare_table(nested, child))
            pieces.extend(line.text for line in lines)
            value = compact("".join(pieces))
            if value != compact(td.text_content()):
                raise ValueError(f"cell mismatch at {value[:60]}")
            yield from pieces


def check(doc, family, md):
    # The first line is a repository notice, outside the publication.
    dom = html(md.split("\n", 1)[1])
    for br in dom.iter("br"):
        br.tail = "\n" + (br.tail or "")
    tables = iter(dom.xpath(".//table[not(ancestor::table)]"))
    chars = visible(doc)
    body = " ".join(dom.text_content().split())
    if not body:
        raise ValueError(f"{family} has no rendered text")
    offset = 0
    for b in isa.read(doc, family, lambda *_: ""):
        if b.kind == "table":
            header = compact("".join(c.text for c in b.grid.rows[0]))
            chars.subtract(header * b.grid.repeated_headers)
            lines = compare_table(b.grid, next(tables))
        elif b.kind == "contents":
            next(tables)  # Contents link targets are checked in test_publications.py.
            lines = [html(b.label).text_content()]
            chars.update("SectionPage")
        elif b.kind == "instruction":
            lines = [b.label]
        else:
            lines = [line.text for line in b.lines]
            if b.kind == "list":
                marker = b.lines[0].runs[0].text
                chars.subtract(compact(marker))
                lines[0] = lines[0][len(marker) :]
            if b.kind == "callout":
                label = f"[!{b.label}]"
                chars.update(label)
                lines.insert(0, label)
        for line in lines:
            # Space boundaries within a printed line must survive. Line
            # breaks may become spaces or fall inside a word in a narrow cell.
            expected = " ".join(line.split())
            if body.startswith(" ", offset):
                offset += 1
            if not body.startswith(expected, offset):
                raise ValueError(
                    f"{family} PDF p. {b.page + 1}, {b.kind}: expected {expected[:60]}"
                )
            offset += len(expected)
    if offset != len(body) or next(tables, None) is not None:
        raise ValueError(f"{family} contains extra rendered text or tables")
    rendered = Counter(compact(body))
    if rendered != chars:
        raise ValueError(f"{family}: missing {chars - rendered}, extra {rendered - chars}")
    return rendered.total()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, help="directory of PDFs named <family>.pdf")
    parser.add_argument("families", nargs="*", help="ISA keys in sources.json, default all")
    parser.add_argument("--output", type=Path, default=regenerate.HERE.parent)
    args = parser.parse_args()
    manuals = [key for key in regenerate.SOURCES if "-" not in key]
    for name in args.families or manuals:
        if name not in manuals:
            parser.error(f"unknown ISA family {name!r}")
        md = (args.output / name / "README.md").read_text(encoding="utf-8")
        with regenerate.source(
            args.sources / f"{name}.pdf", regenerate.SOURCES[name], False
        ) as doc:
            count = check(doc, name, md)
            print(f"{name}: {len(doc)} pages, {count} non-whitespace characters, all cells match")


if __name__ == "__main__":
    main()
