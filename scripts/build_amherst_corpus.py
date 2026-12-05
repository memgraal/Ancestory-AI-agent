"""Build a selected public-domain town-report corpus from Internet Archive OCR."""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from ancestory.archive import Archive, ArchivePage

REPORTS = (
    (41, 1911, (13, 19, 22, 33, 38)),
    (42, 1912, (6, 21, 22, 32, 38, 53)),
    (43, 1913, (6, 28, 29, 34, 41)),
    (44, 1914, (6, 16, 32, 38, 39)),
    (45, 1915, (6, 20, 34, 39, 49)),
    (46, 1916, (5, 13, 18, 29, 36)),
    (47, 1917, (5, 11, 23, 30, 51)),
    (48, 1918, (6, 27, 28, 30, 55)),
    (49, 1919, (5, 13, 27, 28, 48)),
    (50, 1921, (5, 32, 35, 37, 62)),
)
MIRROR = re.compile(r"ia[0-9]+\.(?:us|ca)\.archive\.org")
MAX_BYTES = 8_000_000
ANNOTATIONS = Path(__file__).with_name("amherst-pages.json")


def fetch(url: str) -> bytes:
    with urlopen(url, timeout=30) as response:
        content = response.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("Internet Archive file exceeds the download limit")
    return content


def load_ocr(identifier: str, cache: Path) -> bytes:
    name = f"{identifier}_djvu.xml"
    local = cache / name
    if local.exists():
        return local.read_bytes()
    metadata = json.loads(fetch(f"https://archive.org/metadata/{identifier}"))
    directory = metadata["dir"]
    if not re.fullmatch(rf"/[0-9]+/items/{re.escape(identifier)}", directory):
        raise ValueError(f"Unexpected storage path for {identifier}")
    for host in (metadata.get("d1"), metadata.get("d2")):
        if not isinstance(host, str) or not MIRROR.fullmatch(host):
            continue
        try:
            data = fetch(f"https://{host}{directory}/{name}")
        except (URLError, TimeoutError):
            continue
        local.write_bytes(data)
        return data
    raise OSError(f"Could not download OCR for {identifier}")


def slide_text(node: ET.Element) -> str:
    return "\n".join(filter(None, (
        " ".join((word.text or "").strip() for word in line.findall("WORD")).strip()
        for line in node.findall(".//LINE")
    )))


def report_pages(report: tuple[int, int, tuple[int, ...]], cache: Path, notes: dict) -> list[ArchivePage]:
    suffix, year, scan_indices = report
    identifier = f"annualreportamhe00amhe_{suffix}"
    objects = ET.fromstring(load_ocr(identifier, cache)).findall(".//OBJECT")
    pages = []
    for index in scan_indices:
        key = f"amherst-{year}-n{index}"
        annotation = notes.get(key)
        if annotation:
            title = annotation["title"]
            text = annotation["text"]
            locator = f"Amherst annual report ({year}) · scan n{index} · checked transcription"
        else:
            title = f"Amherst annual report ({year})"
            text = slide_text(objects[index])
            locator = f"Amherst annual report ({year}) · scan n{index} · OCR"
        if len(text) < 400:
            raise ValueError(f"Selected page {key} has too little text")
        pages.append(ArchivePage(
            id=key, document=identifier, title=title, locator=locator, text=text,
            url=f"https://archive.org/details/{identifier}/page/n{index}/mode/1up",
        ))
    return pages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("archive-data/amherst.jsonl"))
    parser.add_argument("--cache", type=Path, default=Path("archive-data/.amherst-cache"))
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    annotations = json.loads(ANNOTATIONS.read_text(encoding="utf-8"))
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = [page for group in pool.map(
            lambda report: report_pages(report, args.cache, annotations), REPORTS,
        ) for page in group]
    archive = Archive(pages)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    temp = args.out.with_suffix(".jsonl.tmp")
    temp.write_text("\n".join(page.model_dump_json() for page in archive.pages.values()) + "\n", encoding="utf-8")
    temp.replace(args.out)
    print(f"{len(REPORTS)} reports, {len(archive.pages)} pages -> {args.out}")


if __name__ == "__main__":
    main()
