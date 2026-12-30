"""Convert the pinned CDNA white papers using their text and illustrated regions."""

import re
import textwrap
from dataclasses import dataclass
from html import escape

import pymupdf

# These pages mix raster images with labels, legends and vector graphics.
# The bounds are PDF page (1-based) and top/bottom in points. Captions remain
# searchable outside the crop. Figure numbers follow the printed captions.
# The last field supplies image alt text.
# fmt: off
FIGURES = {
    "cdna1": [
        (2, 421, 690, "1", "RDNA for real-time gaming and CDNA for high performance compute"),
        (3, 237, 623, "2", "MI100 shader engines, L2, memory controllers and xGMI links"),
        (4, 459, 595, "3", "Four GPUs in a fully connected Infinity Fabric hive"),
        (5, 44, 284, "4", "Speedup over PCIe 4.0 for ResNeXt101, BERT and DLRM"),
        (6, 42, 369, "5", "Compute unit and SIMD with vector and scalar register files"),
        (7, 43, 251, "6", "NAMD, CHOLLA, PIConGPU and GESTS performance comparisons"),
        (7, 449, 645, "7", "ROCm 2.0, 3.0 and 4.0 software stacks from 2018 to 2020"),
        (8, 340, 713, "7-detail", "ROCm 4.0 libraries, tools and programming models"),
        (10, 43, 209, "8", "Porting times for HACC, SPECFEM3D, QUDA and CHOLLA"),
    ],
    "cdna2": [
        (3, 90, 685, "1a", "Four compute engines and shared L2 on one GCD"),
        (4, 42, 319, "1b", "Two GCDs with HBM and Infinity Fabric links"),
        (6, 43, 598, "2a", "Four MI250X modules connected to one EPYC CPU and four NICs"),
        (7, 43, 586, "2b", "Four MI250 modules, two EPYC CPUs and optional PCIe switches"),
        (8, 43, 424, "2c", "Rings linking 16 GCDs across eight MI250 modules"),
        (9, 33, 356, "2d", "Two pairs of MI210 GPUs connected by Infinity Fabric links"),
        (9, 390, 709, "2e", "Two groups of four interconnected MI210 GPUs"),
        (10, 170, 299, "3", "Four Matrix Core Units and four 16-wide SIMDs per CU"),
        (13, 41, 333, "5", "ROCm deployment tools, libraries, compilers, APIs and drivers"),
    ],
    "cdna3": [
        (3, 122, 420, "1", "Exploded package view with XCDs, CCDs, IODs and HBM3 stacks"),
        (4, 133, 554, "2", "Six XCDs and three CCDs in MI300A, eight XCDs in MI300X and MI325X"),
        (5, 240, 418, "3", "XCD with hardware scheduler, four compute accelerators and 4 MB L2"),
        (6, 324, 434, "4", "Scheduler, local data share, matrix and shader cores, and L1 cache"),
        (8, 129, 423, "5", "Bit widths for FP64, FP32, TF32, FP16, BFLOAT16, FP8 and INT8"),
        (9, 478, 754, "6", "Bandwidth between XCDs, L2, Infinity Cache and HBM3"),
        (12, 189, 505, "7", "Separate CPU and GPU memory compared with unified HBM on an APU"),
        (13, 206, 737, "8", "MI300A single and triple compute partitions with unified HBM"),
        (14, 124, 756, "8-detail", "One, two, four and eight partitions on MI300X and MI325X"),
        (16, 225, 757, "9", "Eight OAMs sharing an Instinct UBB with direct Infinity Fabric links"),
        (18, 214, 667, "10", "Four MI300A APUs with Infinity Fabric, PCIe Gen5, USB 3 and SPI"),
        (19, 308, 754, "11", "ROCm libraries and tools grouped by workload and license"),
    ],
    "cdna4": [
        (3, 117, 456, "1", "Exploded package view with XCDs, IODs, Infinity Cache and HBM3 stacks"),
        (5, 269, 422, "2", "CU0 through CU35, four compute accelerators and 4 MB L2 per XCD"),
        (6, 274, 564, "3", "Eight XCDs connected to Infinity Cache and HBM3E through Infinity Fabric"),
        (7, 415, 683, "4", "FP8, MXFP8, MXFP6 and MXFP4 exponent and significand widths"),
        (10, 314, 685, "5", "Eight XCDs on two IODs with 288 GB HBM3E and Infinity Fabric links"),
        (12, 113, 756, "6", "MI350 Series SPX, DPX, QPX and CPX partition configurations"),
        (14, 113, 648, "7", "Eight MI350 Series GPUs on a UBB with direct Infinity Fabric links"),
        (15, 226, 758, "8", "Racks supporting up to 128 or 96 MI355X GPUs or 64 MI350X GPUs"),
    ],
    "cdna5": [
        (3, 234, 600, "1", "Helios rack beside the MI455X GPU package"),
        (5, 328, 638, "2", "MI455X arrangement of IODs, FCDs, XCDs, global L2 and HBM4"),
        (6, 324, 540, "3", "Eight XCDs, two GPU L2 caches and 12 HBM4 stacks"),
        (7, 457, 728, "4", "Shared exponent and mantissa, per-value exponent and significand widths"),
        (8, 324, 780, "5", "MI455X partitions with 432, 216, 108 or 54 GB per virtual machine"),
        (9, 527, 754, "6", "Memory capacity rises from 288 to 432 GB and bandwidth from 8 to 23.3 TB/s"),
        (11, 163, 512, "7", "SIMD registers, WGP caches, LDS, broadcast accelerator, L2 and HBM4"),
        (15, 110, 345, "8", "Exploded MI455X package showing XCDs, FCDs, IODs and HBM4"),
        (16, 324, 689, "9", "Helios compute and switch trays, cable cartridges, power and leak detection"),
        (17, 355, 732, "10", "Compute tray links for UALoE, Infinity Fabric, UALink128 and Ethernet"),
        (19, 213, 571, "11", "Switch tray with two Ethernet switches and UALoE links"),
        (20, 309, 566, "12", "Failure of a switch tray and isolation of a compute node"),
    ],
}

TABLE_PAGES = {
    "cdna1": (6, 9), "cdna2": (11, 14),
    "cdna3": (7, 21, 22, 23, 24, 25), "cdna4": (8, 18, 19), "cdna5": (21, 22),
}
# fmt: on
TOC = {
    "cdna1": "introduction architecture-overview memory communication compute-units rocm conclusion",
    "cdna2": (
        "introduction architecture-overview memory communication shader-array "
        "matrix-core packed-fp32 rocm products conclusion"
    ),
}


@dataclass
class Line:
    x: float
    y: float
    size: float
    text: str
    kind: str


def restore_marks(page, spans):
    """CDNA5 uses tiny transparent bitmap glyphs for TM, even in table cells."""
    chars = [c for s in spans for c in s["chars"] if c["c"].strip()]
    for img in page.get_image_info():
        if not (img["width"] < 250 and 0.75 < img["width"] / img["height"] < 0.85):
            continue
        x, y, end, bottom = img["bbox"]
        center = (x + end) / 2
        baseline = y + (bottom - y) * 0.57
        glyph = max(
            (c for c in chars if abs(c["origin"][1] - baseline) < 2 and c["origin"][0] < center),
            key=lambda c: c["origin"][0],
        )
        glyph["c"] += "™"


def text_lines(page, family):
    flags = pymupdf.TEXTFLAGS_RAWDICT & ~(
        pymupdf.TEXT_PRESERVE_IMAGES | pymupdf.TEXT_PRESERVE_LIGATURES
    )
    lines = [
        line["spans"]
        for b in page.get_text("rawdict", flags=flags)["blocks"]
        for line in b["lines"]
    ]
    if family == "cdna5":
        restore_marks(page, [s for line in lines for s in line])
    result = []
    for spans in lines:
        pieces = ["".join(c["c"] for c in s["chars"]) for s in spans]
        if not any(t.strip() for t in pieces):
            continue
        main = max(
            (s for s, t in zip(spans, pieces) if t.strip()),
            key=lambda s: (s["chars"][0]["c"] != "™", s["size"]),
        )
        y = main["origin"][1]
        size = main["size"]
        for i, (s, t) in enumerate(zip(spans, pieces)):
            if t.strip() and s["size"] < size * 0.8 and s["origin"][1] < y - 1:
                pieces[i] = "™" if t.strip() == "TM" else f"<sup>{t.strip()}</sup>"
                if t.endswith(" "):
                    pieces[i] += " "
        text = "".join(pieces)
        kind = ""
        if main["font"] == "Consolas":
            kind = "code"
            text = text.rstrip()
        else:
            text = " ".join(text.split())
            text = re.sub(r"™ +([,;.])", r"™\1", text)
            if family == "cdna3" and size < 7.1 and text.startswith("MI300-"):
                # The superscript at the foot of page 6 occupies its own line.
                text = f"<sup>{text}</sup>"
            color = main["color"]
            if color in (0x007C97, 0x488094) or text == "ENDNOTES":
                kind = "##" if family in TOC or size > 15 or text == "ENDNOTES" else "###"
            elif family == "cdna3" and main["font"] == "Klavika-Bold" and size == 12:
                kind = "###"
            elif color == 0x9D9FA2 or (
                family in TOC and size == 8 and main["font"] in ("Klavika-Medium", "Klavika-Bold")
            ):
                kind = "caption"
        # The old layout prints a bare page number near the lower margin.
        if (
            (family == "cdna1" and size == 12 and text == str(page.number + 1))
            or (family == "cdna2" and y > 747)
            or (family not in TOC and y > 764 and spans[0]["origin"][0] > 300)
        ):
            continue
        result.append(Line(spans[0]["origin"][0], y, size, text, kind))
    return sorted(result, key=lambda line: (round(line.y, 1), line.x))


def join(text, line):
    if not text:
        return line
    if text.endswith("\u00ad"):
        return text[:-1] + line
    if text.endswith("-</sup>") and line.startswith("<sup>"):
        return text.removesuffix("</sup>") + line.removeprefix("<sup>")
    if line.startswith("<sup>"):
        return text + line
    if text.endswith("-") or re.search(r"\bhttps?://\S+$", text):
        return text + line
    return text + " " + line


def take(lines, top, bottom, left=0, right=612):
    selected, remaining = [], []
    for line in lines:
        if top <= line.y < bottom and left <= line.x < right:
            selected.append(line)
        else:
            remaining.append(line)
    lines[:] = remaining
    return selected


def combine(lines):
    text = ""
    for line in lines:
        text = join(text, line.text)
    return text


def table(rows):
    def format_row(row):
        return "| " + " | ".join(v.replace("|", "&#124;") for v in row) + " |"

    output = [format_row(rows[0]), format_row(["---"] * len(rows[0]))]
    for row in rows[1:]:
        if not any(row):
            continue
        if row[0] and not any(row[1:]):
            row = [f"**{row[0]}**"] + row[1:]
        output.append(format_row(row))
    return "\n".join(output)


def grids(page, family, lines):
    """Yield rows in printed reading order, keeping superscripts and wrapped URLs."""
    number = page.number + 1
    if family == "cdna5":
        # The grid is rasterized. Each left cell sets the baseline for its row.
        ranges = [(130, 300), (305, 660)] if number == 21 else [(85, 655)]
        for start, end in ranges:
            section = take(lines, start, end)
            rows = []
            for key in [s for s in section if s.x < 306]:
                values = take(section, key.y - 11, key.y + 11, 306)
                rows.append([key.text, combine(values)])
                section.remove(key)
            if section:
                raise ValueError(section)
            if number == 21:
                # The centered title spans both cells above the value column.
                rows[0].reverse()
            yield start, rows
        return
    # Some illustrations contain smaller grids. Only the largest table on
    # each of the reviewed pages is a data table.
    grid = max(page.find_tables().tables, key=lambda t: len(t.cells))
    rows = []
    for row in grid.rows:
        values = []
        for cell in row.cells:
            if cell is None:
                # The first column of CDNA3 Figure 13 spans four rows.
                values.append("")
                continue
            left, top, right, bottom = cell
            values.append(combine(take(lines, top, bottom, left - 0.2, right)))
        if values == ["THERMAL", "Passive/Liquid Passive", "Passive/Liquid Liquid"]:
            # CDNA4 revision C covers the original row with a replacement.
            values = ["THERMAL", "Passive/Liquid", "Passive/Liquid"]
        rows.append(values)
    yield grid.bbox[1], rows


def grouped_table(rows):
    """CDNA3 Figure 13 has two row groups and no column headers."""
    body = ["<table>"]
    for group, name, description, url in rows:
        heading = f'<th rowspan="4">{escape(group)}</th>' if group else ""
        link = f'<a href="{escape(url)}">{escape(url)}</a>'
        body.append(
            f"<tr>{heading}<td>{escape(name)}</td><td>{escape(description)}</td><td>{link}</td></tr>"
        )
    body.append("</table>")
    return "\n".join(body)


def cover(lines, family):
    if family == "cdna3":
        # This cover is a single image with no embedded text.
        return [
            "# AMD CDNA™ 3 ARCHITECTURE",
            "The All-New AMD GPU Architecture for the Modern Era of HPC and AI",
        ]
    title = [s for s in lines if s.size > 20 or s.text == "INTRODUCING"]
    return ["# " + combine(title), combine([s for s in lines if s not in title])]


def contents(lines, family):
    ids = [family + "-" + name for name in TOC[family].split()]
    cells = take(lines, 0, 211 if family == "cdna1" else 267)
    heading, *body = [s.text for s in cells]
    rows = [body[:2]]
    for key, label, page in zip(ids, body[2::2], body[3::2], strict=True):
        rows.append([f"[{label}](#{key})", page])
    return [f"## {heading}", table(rows)], ids


def packed_fp32(lines):
    parts = []
    for start, end in [(0, 306), (306, 612)]:
        label, *code = take(lines, 170, 400, start, end)
        body = (
            code[0].text.strip() + "\n" + textwrap.dedent("\n".join(line.text for line in code[1:]))
        )
        parts.append(f"**{label.text}**\n\n```cpp\n{body}\n```")
    return "\n\n".join(parts)


def figure(page, family, top, bottom, name, alt, assets):
    left = 40 if family in TOC else 26
    if (family, name) in (("cdna2", "2b"), ("cdna4", "3"), ("cdna5", "2")):
        left = 12
    rect = pymupdf.Rect(left, top, 612 - left, bottom)
    pix = page.get_pixmap(clip=rect, matrix=pymupdf.Matrix(4, 4))
    if family == "cdna5" and name == "5":
        # This legend extends down to the left of the running footer.
        pix.set_rect(pymupdf.IRect(300 * 4, 756 * 4, 612 * 4, 780 * 4), (255, 255, 255))
    filename = f"figure-{name}.png"
    assets[filename] = pix.tobytes("png")
    return f"![{alt}](whitepaper-assets/{filename})"


def paragraphs(lines):
    """Join consecutive printed lines, stopping at headings and list items."""
    current = None
    previous = None
    for line in lines:
        item = re.match(r"^(?:\d+\.|•|\*(?= [A-Z]))(?:\s|$)", line.text)
        if (
            previous
            and previous.kind == line.kind
            and line.y - previous.y < 1.45 * previous.size
            and not item
        ):
            current.text = join(current.text, line.text)
        else:
            if current:
                yield current
            current = line
        previous = line
    if current:
        yield current


def links(page, family, value):
    label = {
        ("cdna2", 2): "OCP Accelerator Module",
        ("cdna3", 8): "OCP 8-bit Floating Point Specification",
        ("cdna5", 23): "AMD Instinct MI400 Series webpage",
    }.get((family, page.number + 1))
    if label and label in value:
        (link,) = page.get_links()
        # The CDNA3 annotation prefixes the actual URL with a PDF viewer URI.
        url = link["uri"]
        value = value.replace(label, f"[{label}]({url[url.index('https://') :]})")
    for short in ["AMD.com/ROCm", "AMD.com/INSTINCT"]:
        value = value.replace(" " + short, f" [{short}](https://{short})")
    return value


def convert(doc: pymupdf.Document, family: str) -> tuple[str, dict[str, bytes]]:
    """Return the paper body and files relative to its whitepaper-assets directory."""
    assets = {}
    chunks = []
    ids = []
    for page in doc:
        num = page.number + 1
        lines = text_lines(page, family)
        blocks = []
        if num == 1:
            chunks.extend(cover(lines, family))
            continue
        if num == 2 and family in TOC:
            toc, ids = contents(lines, family)
            chunks.extend(toc)
        for n, top, bottom, name, alt in FIGURES[family]:
            if n == num:
                take(lines, top, bottom)
                blocks.append((top, figure(page, family, top, bottom, name, alt, assets)))
        if family == "cdna2" and num == 12:
            blocks.append((170, packed_fp32(lines)))
        if family == "cdna2" and num == 16:
            terms = take(lines, 55, 195, 0, 306) + take(lines, 55, 195, 306)
            blocks.append((55, "\n".join("- " + line.text for line in terms)))
        if num in TABLE_PAGES[family]:
            for y, rows in grids(page, family, lines):
                if (family, num) in (("cdna3", 24), ("cdna3", 25), ("cdna4", 19), ("cdna5", 22)):
                    # Skip only the repeated column labels and architecture row.
                    previous = chunks[-1]
                    if rows[:2] == previous[:2]:
                        rows = rows[2:]
                    elif rows[0] == previous[0]:
                        rows = rows[1:]
                    previous.extend(rows)
                elif family == "cdna3" and num == 22:
                    blocks.append((y, grouped_table(rows)))
                else:
                    blocks.append((y, rows))
        for para in paragraphs(lines):
            value = links(page, family, para.text)
            if value.startswith("• "):
                value = "- " + value[2:]
            if value.startswith("* "):
                value = "\\" + value
            if family == "cdna1" and num == 11 and para.x > 69:
                # Two indented paragraphs continue numbered endnote 5.
                value = "   " + value
            if family == "cdna4" and num == 21:
                value = value.replace(".MI350-005:", ".\n\nMI350-005:")
            if family == "cdna5" and num == 24:
                value = re.sub(r"^([12]) ", r"**\1** ", value)
            if para.kind.startswith("#"):
                if ids and not (family == "cdna1" and num == 9):
                    value = f'<span id="{ids.pop(0)}"></span>{value}'
                value = f"{para.kind} {value}"
            elif para.kind == "caption":
                value = f"**{value}**"
            blocks.append((para.y, value))
        entries = [value for _, value in sorted(blocks, key=lambda b: b[0])]
        # These pages start in the middle of a paragraph.
        if entries and (family, num) in (
            ("cdna1", 11),
            ("cdna4", 11),
            ("cdna4", 17),
            ("cdna4", 21),
        ):
            chunks[-1] = join(chunks[-1], entries.pop(0))
        chunks.extend(entries)
    if ids:
        raise ValueError(f"Unmatched table of contents entries: {ids}")
    markdown = "\n\n".join(table(item) if isinstance(item, list) else item for item in chunks)
    return markdown + "\n", assets
