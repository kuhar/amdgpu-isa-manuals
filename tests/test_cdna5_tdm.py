"""Regression checks for the CDNA5 July 2026 tensor DMA descriptor."""

import re
import unittest
from pathlib import Path

import cmarkgfm
import lxml.html


def text(node):
    return " ".join(" ".join(node.itertext()).split())


class TensorDescriptor(unittest.TestCase):
    manual_path = Path(__file__).resolve().parents[1] / "cdna5" / "README.md"

    @classmethod
    def setUpClass(cls):
        md = cls.manual_path.read_text()
        html = cmarkgfm.github_flavored_markdown_to_html(
            md, options=cmarkgfm.Options.CMARK_OPT_UNSAFE
        )
        cls.document = lxml.html.fragment_fromstring(html, create_parent=True)

    def rows(self, number):
        caption = next(el for el in self.document if text(el).startswith(f"Table {number}."))
        table = next(el for el in caption.itersiblings() if el.tag == "table")
        return table.xpath("./tr | ./thead/tr | ./tbody/tr")[1:]

    def test_vimage(self):
        fields = {text(row[0]): row[-1] for row in self.rows(61)}
        self.assertEqual(
            text(fields["OP"]).split(), ["TENSOR_LOAD_TO_LDS", "TENSOR_STORE_FROM_LDS"]
        )
        self.assertIn("running in a cluster", text(fields["VADDR1"]))
        self.assertEqual(fields["TFE"].get("rowspan"), "8")

    def test_descriptor_ranges(self):
        # Every encoded bit belongs to exactly one field, including those
        # on the continuation pages of Tables 63 and 64.
        for number, width in enumerate((128, 256, 128, 128), start=62):
            with self.subTest(table=number):
                bits = 0
                for row in self.rows(number):
                    hi, _, lo = text(row[0]).partition(":")
                    self.assertEqual(int(lo or hi), bits)
                    self.assertEqual(int(hi) + 1 - bits, int(text(row[1])))
                    bits = int(hi) + 1
                self.assertEqual(bits, width)

    def test_descriptor_encodings(self):
        group0 = {text(row[2]): row for row in self.rows(62)}
        self.assertIn("NULL Tensor", text(group0["count"][-1]))
        self.assertEqual(group0["nv"][-1].get("rowspan"), "3")
        self.assertIn("override", text(group0["nv"][-1]))
        fields = {text(row[0]): row for row in self.rows(63)}
        self.assertIn("3: 8 byte", text(fields["17:16"][-1]))
        self.assertIn("7: 256 DWORDs", text(fields["24:22"][-1]))
        self.assertIn("127: 128 DWORDs", text(fields["31:25"][-1]))
        self.assertEqual(text(fields["47:32"][2]), "atomic_barrier_address[18:3]")
        fields = {text(row[0]): row for row in self.rows(64)}
        self.assertIn("lds_addr_increment", text(fields["63:32"][2]))
        self.assertIn("global_addr_increment", text(fields["111:64"][2]))
        self.assertEqual(text(fields["127:112"][2]), "tile_dim3 or iterate_count")
        self.assertIn("255: 256", text(fields["127:112"][-1]))

    def test_gather(self):
        for group in range(2):
            rows = self.rows(66 + group)
            self.assertEqual(len(rows), 4)
            for word, row in enumerate(rows):
                start = 32 * word
                index = 4 * group + word
                bits = f"{start + 31}:{start}"
                self.assertEqual(text(row[0]), bits)
                (modes,) = row.xpath("./td/table")
                self.assertEqual(
                    modes.xpath(".//th/text()"), ["16-bit row-index mode", "32-bit row-index mode"]
                )
                (wide,) = modes.xpath(".//td[@rowspan='2']")
                self.assertEqual(text(wide), f"{bits} row_index_{index}")
                # AMD prints the same two bit ranges for indices 12/13 and
                # 14/15 on PDF p. 156. Keep what the source actually says.
                half = 96 if index == 6 else start
                expected = [
                    (f"[{half + 15}:{half}]", str(2 * index)),
                    (f"[{half + 31}:{half + 16}]", str(2 * index + 1)),
                    (bits, str(index)),
                ]
                pairs = re.findall(r"(\[?\d+:\d+\]?) row_index_(\d+)", text(row))
                self.assertCountEqual(pairs, expected)

    def test_addressing(self):
        start = next(el for el in self.document if text(el).startswith("10.11.2. "))
        section = []
        for el in start.itersiblings():
            if text(el).startswith("10.11.3. "):
                break
            section.append(el)
        self.assertEqual(sum(len(el.xpath(".//img")) for el in section), 2)
        code = next(el for el in section if el.tag == "pre" and "bytesStored" in text(el))
        self.assertRegex(text(code), r"^Laddr = D#\.lds_addr .* bytesStored = 0 .* dataSize =")
        self.assertIn("&& (bytesStored >> 3) >= (1 << D#.pad_interval)", text(code))

    def test_counters_and_messages(self):
        counts = self.document.xpath(".//tr[td[1]='TENSORcnt']")
        self.assertEqual(len(counts), 3)
        self.assertEqual(text(counts[1][1]), "31:26")
        self.assertIn("Decremented by 1", text(counts[2][2]))
        (message,) = self.document.xpath(".//tr[td[1]='RTN_SAVE_WAVE_HAS_TDM']")
        self.assertEqual(text(message[1]), "0x98")
        self.assertIn("outstanding TDM ops", text(message[2]))
        self.assertIn("Only the trap handler", text(message[2]))


if __name__ == "__main__":
    unittest.main()
