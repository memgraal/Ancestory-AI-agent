"""Build a compact name → PDF page index, without redistributing scans or OCR."""

import argparse
import re
from pathlib import Path

import pypdfium2 as pdf

ENTRY = re.compile(
    r"^([A-ZĂÂÎȘŞŢȚ]{3,}(?:-[A-ZĂÂÎȘŞŢȚ]+)? [^\W\d_]+(?: [^\W\d_]+){0,2}),"
    r"\s*a[. ]+n[. ]+(18\d\d|19[0-4]\d)\b"
    r"(?:[,\s]+(?:R\.[I1]\.\s*(\d{1,4}),\s*)?"
    r"(decedat|dispărut)\s+(\d{2}\.\d{2}\.194[1-6])(?:,\s*([A-Z][a-zăâîţşșț]+))?)?", re.M
)
HEADING = re.compile(r"^(?:s|or)\. ([A-ZĂÂÎȘŞŢȚ -]{3,40})$", re.M)


def pages(path: Path):
    prior = ""
    with pdf.PdfDocument(path) as book:
        for number, page in enumerate(book, 1):
            text = page.get_textpage()
            headings = HEADING.findall(text.get_text_bounded().replace("\r", ""))
            # A heading in the middle of a two-column page can split two villages.
            # Keep it for navigation, never assign it to every name on that page.
            if headings:
                prior = f"{number}:{headings[-1].strip()}"
            entries = []
            mid = page.get_width() / 2
            for left in (0, mid):
                column = text.get_text_bounded(left, 0, left + mid, page.get_height())
                lines = re.sub(r"\s*\n\s*", "\n", column.replace("\r", ""))
                lines = re.sub(r"(?<=[a-zăâîşţșț])\n(?=[A-ZĂÂÎȘŞŢȚ][a-z])", " ", lines)
                for name, year, unit, fate, date, place in ENTRY.findall(lines):
                    value = f"{name} ({year})"
                    if fate:
                        value += f", R.I.{unit}" if unit else ""
                        value += f", {fate} {date}"
                        value += f", {place}" if place else ""
                    entries.append(value)
            if entries:
                yield "|".join([str(number), prior, *entries])
            else:
                prior = ""
            page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Directory with cartea1.pdf … cartea7.pdf")
    args = parser.parse_args()
    target = Path(__file__).resolve().parents[1] / "src/ancestory/moldova.txt"
    with target.open("w", encoding="utf-8", newline="\n") as out:
        for volume in range(1, 8):
            path = args.directory / f"cartea{volume}.pdf"
            for row in pages(path):
                print(f"{volume}|{row}", file=out)


if __name__ == "__main__":
    main()
