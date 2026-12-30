#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf==1.28.2"]
# ///
"""Regenerate or check Markdown and illustrations from pinned AMD PDF editions."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

import isa
import pymupdf
import whitepaper
from notices import MANUAL_NOTICE, WHITEPAPER_NOTICE

HERE = Path(__file__).resolve().parent
SOURCES = json.loads((HERE / "sources.json").read_text())
FIGURES = json.loads((HERE / "isa_figures.json").read_text())


def source(path: Path, record: dict, download: bool) -> pymupdf.Document:
    fetch = download and not path.exists()
    if fetch:
        req = Request(record["url"], headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=60) as response:
            data = response.read()
    else:
        data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != record["sha256"] or len(data) != record["bytes"]:
        raise ValueError(f"{path.name}: expected SHA-256 {record['sha256']}, got {digest}")
    doc = pymupdf.open(stream=data, filetype="pdf")
    if len(doc) != record["pages"]:
        raise ValueError(f"Unexpected page count in {path.name}")
    if fetch:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
    return doc


def publication(doc: pymupdf.Document, key: str, record: dict) -> tuple[dict[Path, bytes], Path]:
    family, _, kind = key.partition("-")
    if kind == "whitepaper":
        notice = WHITEPAPER_NOTICE
        md, subdir = "whitepaper.md", "whitepaper-assets"
        body, assets = whitepaper.convert(doc, family)
    else:
        notice = MANUAL_NOTICE
        md, subdir = "README.md", "assets"
        body, assets = isa.convert(doc, family, FIGURES)
    text = notice.format(source_url=record["url"]) + "\n\n" + body
    files = {Path(family, md): text.encode("utf-8")}
    directory = Path(family, subdir)
    files.update({directory / name: data for name, data in assets.items()})
    return files, directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, help="directory of PDFs named <publication>.pdf")
    parser.add_argument("publications", nargs="*", help="keys in sources.json, default all")
    parser.add_argument(
        "--output", type=Path, default=HERE.parent, help="output root, default the repository"
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="fetch missing PDFs, verifying their hashes before saving",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare all Markdown and asset bytes without writing them",
    )
    args = parser.parse_args()
    names = args.publications or SOURCES
    unknown = set(names) - SOURCES.keys()
    if unknown:
        parser.error("unknown publication(s): " + ", ".join(sorted(unknown)))
    failed = False
    for name in names:
        record = SOURCES[name]
        with source(args.sources / f"{name}.pdf", record, args.download) as doc:
            files, directory = publication(doc, name, record)
        changed = 0
        for relative, data in files.items():
            dest = args.output / relative
            if dest.exists() and dest.read_bytes() == data:
                continue
            changed += 1
            if args.check:
                failed = True
                print(f"differs: {relative}")
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
        # Report obsolete assets without deleting them.
        for dest in sorted((args.output / directory).glob("*")):
            if dest.relative_to(args.output) not in files:
                print(f"unexpected asset: {dest}")
                failed = True
        print(f"{name}: {record['pages']} pages, {len(files) - 1} assets, {changed} differences")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
