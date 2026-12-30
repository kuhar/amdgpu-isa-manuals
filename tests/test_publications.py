"""Regressions checked in the rendered conversions, without a PDF download."""

import json
import re
import unittest
from pathlib import Path

import cmarkgfm
import lxml.html

ROOT = Path(__file__).resolve().parents[1]

# Contents entries, image placements, instruction headings, definition rows.
# The two styles of manual use different structures for instruction definitions.
ISA = {
    "cdna1": (180, 73, 0, 1215),
    "cdna2": (181, 68, 0, 1134),
    "cdna3": (173, 65, 1480, 0),
    "cdna4": (176, 67, 1573, 0),
    "cdna5": (242, 92, 1681, 0),
    "rdna1": (204, 75, 0, 1106),
    "rdna2": (203, 75, 0, 1120),
    "rdna3": (234, 88, 1464, 0),
    "rdna3.5": (236, 88, 1522, 0),
    "rdna4": (253, 96, 1566, 0),
    "vega": (184, 71, 0, 1175),
    "vega7": (185, 71, 0, 1184),
}

# Numbered captions, images, tables, rows, filled cells, superscript callouts.
PAPERS = {
    "cdna1": (10, 9, 3, 25, 96, 9),
    "cdna2": (12, 9, 3, 47, 172, 16),
    "cdna3": (15, 12, 4, 76, 287, 8),
    "cdna4": (10, 8, 2, 56, 191, 12),
    "cdna5": (12, 12, 2, 40, 73, 5),
}


def render(path):
    html = cmarkgfm.github_flavored_markdown_to_html(
        path.read_text(), options=cmarkgfm.Options.CMARK_OPT_UNSAFE
    )
    return lxml.html.fragment_fromstring(html, create_parent=True)


def rows(table):
    return table.xpath("./thead/tr | ./tbody/tr | ./tr")


def text(element):
    return " ".join(element.text_content().split())


class Publications(unittest.TestCase):
    def test_references(self):
        sources = json.loads((ROOT / "scripts" / "sources.json").read_text())
        self.assertEqual(set(sources), ISA.keys() | {f"{key}-whitepaper" for key in PAPERS})
        for key, source in sources.items():
            with self.subTest(publication=key):
                family, _, kind = key.partition("-")
                folder = ROOT / family
                body = render(folder / ("whitepaper.md" if kind else "README.md"))
                anchors = body.xpath(".//@id")
                self.assertEqual(len(anchors), len(set(anchors)))
                links = body.xpath(".//a/@href")
                self.assertIn(source["url"], links)
                used = {a[1:] for a in links if a.startswith("#")}
                self.assertFalse(used.difference(anchors))
                self.assertTrue(all(img.get("alt") for img in body.iter("img")))
                images = {folder / src for src in body.xpath(".//img/@src")}
                self.assertEqual(
                    images, set((folder / ("whitepaper-assets" if kind else "assets")).iterdir())
                )

    def test_isa_contents(self):
        for family, (toc, figures, headings, definitions) in ISA.items():
            with self.subTest(family=family):
                body = render(ROOT / family / "README.md")
                agreement = body.xpath("./ol[1]/li")
                self.assertEqual(len(agreement), 9 if family in ("cdna3", "cdna4") else 8)
                self.assertIn("5 May 2009.", text(agreement[-3]))
                self.assertTrue(text(agreement[-1]).endswith("representative of AMD."))
                self.assertEqual(len(body.xpath(".//img")), figures)
                headers = [el for el in body if re.fullmatch("h[1-6]", el.tag)]
                dest = {
                    x: text(h).removeprefix("Chapter ") for h in headers for x in h.xpath(".//@id")
                }
                entries = body.xpath("./table[1]//a")
                self.assertEqual(len(entries), toc)
                for entry in entries:
                    self.assertEqual(text(entry), dest[entry.get("href")[1:]])
                self.assertEqual(
                    sum(bool(re.fullmatch(r"\w+ \d+", text(h))) for h in headers), headings
                )
                count = 0
                for table in body.iter("table"):
                    title, *rest = rows(table)
                    if [text(cell) for cell in title] == ["Opcode", "Name", "Description"]:
                        count += len(rest)
                self.assertEqual(count, definitions)

    def test_recovered_table_rows(self):
        body = render(ROOT / "rdna2" / "README.md")
        bounds = body.xpath(".//table[.//th[text()='OOB SELECT']]")[0]
        last = rows(bounds)[-1]
        self.assertEqual(text(last[0]), "3")
        self.assertIn("|| (offset+payload > stride)", text(last[1]))
        self.assertIn("sgpr_offset", text(last[2]))
        body = render(ROOT / "cdna4" / "README.md")
        counts = []
        for table in body.iter("table"):
            ops = re.findall(r"\bCVT_SCALE_[A-Z0-9_]+", " ".join(table.itertext()))
            if ops:
                counts.append(len(ops))
        self.assertEqual(counts, [47, 47])
        body = render(ROOT / "rdna4" / "README.md")
        pairs = ["0", "DS_PARAM_LOAD", "1", "DS_DIRECT_LOAD"]
        self.assertTrue(any([text(c) for c in r] == pairs for r in body.iter("tr")))
        self.assertIn("or _HI", text(body))
        self.assertTrue(body.xpath(".//ol/li/ul/li[contains(., 'S_SETHALT')]"))

    def test_inline_code(self):
        for family in ["rdna3", "rdna3.5"]:
            with self.subTest(family=family):
                body = render(ROOT / family / "README.md")
                self.assertTrue(body.xpath(".//code[text()='ldexp()']"))
                self.assertFalse(body.xpath(".//sub[text()='ldexp()']"))
                (memory,) = body.xpath(".//pre/code[starts-with(., 'SHARED_BASE = ptr32')]")
                self.assertEqual(len(memory.text_content().splitlines()), 4)

    def test_white_papers(self):
        for family, expected in PAPERS.items():
            with self.subTest(family=family):
                body = render(ROOT / family / "whitepaper.md")
                captions = [
                    el for el in body.iter("strong") if re.match(r"(Figure|Table) \d", text(el))
                ]
                actual = (
                    len(captions),
                    len(body.xpath(".//img")),
                    len(body.xpath(".//table")),
                    len(body.xpath(".//tr")),
                    len(body.xpath(".//tr/*[normalize-space()]")),
                    len(body.xpath(".//sup")),
                )
                self.assertEqual(actual, expected)
        body = render(ROOT / "cdna2" / "whitepaper.md")
        self.assertEqual(len(body.xpath(".//pre/code")), 2)
        body = render(ROOT / "cdna3" / "whitepaper.md")
        (resources,) = body.xpath(".//table[.//th[@rowspan='4']]")
        self.assertEqual(len(resources.xpath(".//th[@rowspan='4']")), 2)
        self.assertEqual(len(resources.xpath(".//tr/td/a[@href]")), 8)
        body = render(ROOT / "cdna4" / "whitepaper.md")
        fields = {text(r[0]): [text(c) for c in r[1:]] for r in body.iter("tr")}
        self.assertIn("PID#2258402-D", text(body))
        self.assertEqual(
            fields["P2P RING PEAK AGGREGATE I/O BANDWIDTH"], ["1,008 GB/S (8 GPUs)"] * 2
        )
        self.assertEqual(fields["THERMAL"], ["Passive", "Liquid"])
        self.assertEqual(fields["MAX POWER"], ["1000W", "1400W"])

    def test_operators_in_instruction_tables(self):
        for family, (_, _, _, defs) in ISA.items():
            if not defs:
                continue
            with self.subTest(family=family):
                path = ROOT / family / "README.md"
                body = render(path)
                descriptions = {
                    text(row[1]): row[2]
                    for row in body.iter("tr")
                    if len(row) == 3 and text(row[0]).isdigit()
                }
                reciprocal = descriptions["V_RCP_IFLAG_F32"]
                self.assertIn("2**32", text(reciprocal))
                self.assertIn("2**31", text(reciprocal))
                self.assertTrue(reciprocal.xpath("./br"))
                self.assertIn("S_CBRANCH_CDBGSYS_OR_USER", descriptions)
                self.assertIn("S_CBRANCH_CDBGSYS_AND_USER", path.read_text())
                if family.startswith("rdna"):
                    self.assertIn("<OP>", text(descriptions["S_ANDN2_WREXEC_B64"]))
                else:
                    self.assertIn("SGPR[CSP*4]", text(descriptions["S_CBRANCH_G_FORK"]))

    def test_cdna5_code_and_scale(self):
        body = render(ROOT / "cdna5" / "README.md")
        labels = body.xpath(".//*[text()='Expression']")
        self.assertEqual(len(labels), 1616)
        for label in labels:
            self.assertTrue(label.getnext().xpath(".//code"))
        h = next(el for el in body if text(el) == "S_CMOV_B64 3")
        code = next(el for el in h.itersiblings() if el.tag == "pre")
        self.assertEqual(code.text_content().rstrip(), "if SCC then\n    D0.b64 = S0.b64\nendif")
        row = next(
            r
            for r in body.iter("tr")
            if text(r[0]) == "Max Normal" and r.xpath(".//sup[text()='127']")
        )
        self.assertEqual(row[1].findtext("sup"), "8")
        self.assertEqual(row[3].findtext("sub"), "2")
        self.assertEqual(row[3].findtext("sup"), "127")


if __name__ == "__main__":
    unittest.main()
