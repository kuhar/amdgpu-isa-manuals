# Conversion audit

This audit compares the [previous Markdown](https://github.com/kuhar/amdgpu-isa-manuals/tree/4ca6ba42c7d1e0ec0dcf2758399117be2b84dc04)
with AMD's PDFs and the regenerated Markdown. It covers all 12 ISA manuals
and five CDNA white papers. The [manifest](scripts/sources.json) pins each
source by SHA-256. [CONVERTING.md](CONVERTING.md) gives commands to reproduce
the files and check the rendering. Page references below count the PDF cover
as page 1. The manuals' contents lists use AMD's printed page numbers.

All 12 ISA editions match the dates and page counts of the previous
imports. The CDNA 5 PDF also matches the SHA-256 recorded at import.
The old RDNA 3.5 link stopped serving the PDF, so the manual now points
to [AMD's GPUOpen copy](https://gpuopen.com/download/rdna35_instruction_set_architecture.pdf).

## CDNA 5 tensor data mover

In [§10.11](cdna5/README.md#page-147-1), the previous conversion lost text
or its association with a field in **47 of 64 rows** in Tables 61–67.
One row was missing altogether, 37 were incomplete and nine had lost their
shared descriptions. A row here means one descriptor field or gather word.

| Table | [PDF pages](https://www.amd.com/content/dam/amd/en/documents/instinct-tech-docs/instruction-set-architectures/amd-instinct-cdna5-instruction-set-architecture.pdf#page=149) | Affected rows | Restored content |
|---|---|---:|---|
| 61 | 149 | 9 of 17 | `TENSOR_STORE_FROM_LDS`, the `VADDR1` restriction outside a cluster and the zero requirement shared by `TFE` through `RSRC` |
| 62 | 153 | 8 of 15 | Descriptor counts, null and restore behavior, gather index size and the shared `nv`, `scope` and `th` description |
| 63 | 153–154 | 15 of 16 | Size and padding encodings, `atomic_barrier_address[18:3]`, workgroup mask, timeout and boundary rules |
| 64 | 154–155 | 4 of 4 | Both address increments and the entire `127:112` row for `tile_dim3` or `iterate_count`, including count examples |
| 65 | 155 | 3 of 4 | Stride extent, dimension 4 bounds and the unused-dimension value |
| 66–67 | 155–156 | 8 of 8 | All eight odd-numbered 16-bit indices alongside the 32-bit gather alternatives |

Other recoveries include the unpadded 2D tile diagram, the initializations
of `Laddr` and `bytesStored`, the `TENSORcnt` entry at snapshot bits
`31:26`, clause restrictions, the `RTN_SAVE_WAVE_HAS_TDM` restrictions and
the VIMAGE layouts. The opcode list for tensor load and store at 196 and 197
was already present. An opcode list alone cannot establish that the
descriptor or the instruction description is complete.

**Source ambiguity.** [Table 67 on PDF page 156](https://www.amd.com/content/dam/amd/en/documents/instinct-tech-docs/instruction-set-architectures/amd-instinct-cdna5-instruction-set-architecture.pdf#page=156)
gives indices 12 and 13 the ranges `[111:96]` and `[127:112]` under word
`95:64`. It repeats those ranges for indices 14 and 15 under word `127:96`.
The Markdown preserves both rows as printed. It also preserves the spelling
`tile_timd1_stride` and the use of both `dataSize` and `D#.data_size` in the
addressing example.

## ISA coverage and examples

Each definition is counted within its own section and encoding. The cells
column counts physical source cells, including repeated headers and nested
grids, excluding the contents and instruction headings. Diagrams count
placements, so one image can occur several times.

| Manual | PDF pages | Definitions | Cells | Diagrams | Example of a conversion loss repaired |
|---|---:|---:|---:|---:|---|
| [CDNA 1](cdna1/) | 283 | 1,215 | 10,301 | 73 | `S_NOP` and `GLOBAL_ATOMIC_DEC_X2` missing from Tables 67 and 99 |
| [CDNA 2](cdna2/) | 275 | 1,134 | 9,750 | 68 | 23 duplicate SOP2 rows in Table 55 and missing `S_CALL_B64` in Table 57 |
| [CDNA 3](cdna3/) | 561 | 1,480 | 8,376 | 65 | F64 MFMA producer and consumer names detached from required NOP counts in Table 37 |
| [CDNA 4](cdna4/) | 608 | 1,573 | 9,526 | 67 | Both 47-operation `CVT_SCALE_*` lists missing on pages 47 and 66 |
| [CDNA 5](cdna5/) | 832 | 1,681 | 12,632 | 92 | Tensor descriptors, block-scale exponents and the condition on `S_CMOV_B64` |
| [RDNA 1](rdna1/) | 297 | 1,106 | 10,846 | 75 | Literal `<OP>` hidden in the `S_ANDN2_WREXEC_B64` example |
| [RDNA 2](rdna2/) | 291 | 1,120 | 11,075 | 75 | Table 35 missing the entire `OOB_SELECT = 3` bounds check |
| [RDNA 3](rdna3/) | 609 | 1,464 | 11,086 | 88 | 20 instruction headers missing or rendered as code, including two VOPC comparisons |
| [RDNA 3.5](rdna3.5/) | 653 | 1,522 | 11,356 | 88 | Provoking-vertex SGPR row missing from Table 8 and trap synchronization hidden as HTML |
| [RDNA 4](rdna4/) | 707 | 1,566 | 12,291 | 96 | Table 108 missing the `DS_PARAM_LOAD` and `DS_DIRECT_LOAD` opcode pairs |
| [Vega](vega/) | 296 | 1,175 | 10,070 | 71 | 13 image resource fields missing from Table 39 |
| [Vega 7 nm](vega7/) | 298 | 1,184 | 10,115 | 71 | 198 VOPC definitions rendered under the preceding table's headings |
| **Total** | **5,710** | **16,220** | **127,424** | **929** | |

### What the previous conversions lost

- In the six manuals with prose definitions, 129 of 9,286 entries lacked
  their own instruction heading. Across those manuals, 234 boxed listings
  disappeared, 14 were incomplete and 137 intact listings appeared under
  the preceding instruction. At least 152 complete Notes passages were
  missing.
- CDNA 5 lost 171 of 1,616 Expression labels. Of those 171 bodies, 160
  survived under the right heading, four under the previous heading and
  seven were absent or incomplete. Another 100 labelled expressions were
  attached to the wrong instruction.
- In the six manuals with tabular definitions, 4,814 multiline descriptions
  were flattened. In 1,458 of them a line containing `//` preceded another
  statement. Markdown emphasis turned `2**32` into `232` and removed
  multiplication signs from `SGPR[CSP*4]`.
- At least 806 technical diagram placements were missing, including 756 bit
  layouts. Some remaining crops cut off formulas or combined adjacent figures.
  Four contents entries and seven section headings were missing. Of 399
  resolvable body-link fragments, 316 had lost their links.

### How the regenerated files were checked

The comparison used Poppler to extract text, glyph positions and images,
PyMuPDF to inspect page geometry and links, and cmark-gfm to render complete
files with embedded HTML enabled. It checked the following against the PDFs.

- All 16,220 definitions and 16,446 opcode/name pairs in their respective
  sections, 3,893 Notes passages, 9,625 boxed listings and 1,616 CDNA 5
  primary expressions. Code comparisons kept indentation and line breaks.
- Table text in cell order, nested grids, merged cells and all 4,410 aligned
  bit-value/description pairs. Repeated headers and blank gutters are
  consolidated. Large enumerations use individual rows so values stay
  aligned when a browser wraps the descriptions.
- All 929 diagram placements and their RGB pixels, 84 callouts, 2,451
  contents entries, 2,700 section headings and 399 resolvable body-link
  fragments. Nine references have no destination in the PDFs and retain
  their labels as plain text.
- Word boundaries within each printed line and the order, numbering and
  nesting of 4,392 list items, including 383 numbered items.

## CDNA white papers

Across 101 pages, the regenerated papers retain 59 numbered captions, 50
illustrations, 12 technical tables and two contents tables. The comparison
checked searchable text in reading order and all 819 nonempty table cells
by position. These repairs include the following.

- [CDNA 1](cdna1/whitepaper.md) restores the HPC comparisons and both ROCm stack diagrams.
- [CDNA 2](cdna2/whitepaper.md) restores the GCD diagram and separates the two Packed FP32 examples.
- [CDNA 3](cdna3/whitepaper.md) restores Figure 13's eight-row table of ROCm links and the partitioning examples.
- [CDNA 4](cdna4/whitepaper.md) restores three diagrams and keeps the cooling and power values in separate rows.
- [CDNA 5](cdna5/whitepaper.md) restores the data formats, rack wiring, product illustration and trademark glyphs.

### CDNA 4 edition change

The [archived revision C](https://web.archive.org/web/20260711070555/https://www.amd.com/content/dam/amd/en/documents/instinct-tech-docs/white-papers/amd-cdna-4-architecture-whitepaper.pdf)
matches the original import's SHA-256. Its
[regenerated Markdown](https://github.com/kuhar/amdgpu-isa-manuals/blob/e39020c92a3109af05e2b76074e1375da49c759f/cdna4/whitepaper.md)
is the basis for the conversion audit. The subsequent update to
[AMD's revision D](https://www.amd.com/content/dam/amd/en/documents/instinct-tech-docs/white-papers/amd-cdna-4-architecture-whitepaper.pdf#page=19)
uses the same converter. All eight PNGs are byte-identical across editions.

On pages 13, 19 and 21, revision D changes the Infinity Fabric rate from
38.4 to 36 Gbps and the bandwidth per link in each direction from 76.8
to 72 GB/s. Aggregate P2P bandwidth changes from 1,075.2 to 1,008 GB/s
and total I/O bandwidth from 1,203.2 to 1,136 GB/s. It specifies passive
cooling for MI350X and liquid cooling for MI355X, removes endnote
`MI350-007` and updates the publication identifier to `2258402-D`
(September 28, 2026).

**Figure 5 still prints 1075 GB/s. Table 2 prints 1,008 GB/s.** Both are
preserved as printed in revision D.

## Limits

The audit checks fidelity to the printed source. It cannot establish hardware
behavior or resolve contradictions in AMD's publications. For example,
CDNA 3 Table 56 and CDNA 4 Table 57 already show shifted LDS fields after
`OFFSET1`. The RDNA 2 description of `IMAGE_BVH_INTERSECT_RAY` ends
mid-sentence in the PDF. CDNA 2's Packed FP32 examples use en dashes in
subtraction expressions. These passages remain as printed.

Prose comparisons normalize whitespace and allow words to wrap across lines.
Text inside illustrations remains in the images, with short descriptions
for navigation. Running headers, footers, decorative images and an
unnumbered website screenshot are omitted. The comparisons cover the
complete files locally. [GitHub limits README previews](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes),
and rendering can vary between viewers.
