"""Transcribe Amherst vital-record tables with the VLM into a draft for manual checking.

The tables are printed sideways and the Internet Archive OCR cannot read them.
The script downloads each scan, rotates it when the OCR shows a sideways page,
asks the vision model for a plain row-by-row transcription and writes
scripts/amherst-vital-draft.json. Nothing goes into the corpus until a person
compares the rows with the scan and moves the entry to scripts/amherst-pages.json.

    python scripts/transcribe_vital_scans.py            # costs about 1.2 ₽ per page
"""

import argparse
import asyncio
import base64
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from build_amherst_corpus import fetch, load_ocr, slide_text  # noqa: E402

from ancestory.config import Settings  # noqa: E402
from ancestory.observability import EventLog, estimate_cost  # noqa: E402
from ancestory.yandex import build_client  # noqa: E402

# (report suffix, report year, scan indices) — pages after each "Vital statistics" heading.
VITAL_SCANS = (
    (40, 1902, (63, 64, 65)),
    (41, 1911, (51, 52, 53)),
    (42, 1912, (52, 54)),
    (45, 1915, (57, 58, 59)),
    (46, 1916, (57, 58, 59)),
    (47, 1917, (53, 54, 55)),
    (48, 1918, (57, 58, 59)),
)
DRAFT = Path(__file__).with_name("amherst-vital-draft.json")
PROMPT = """You transcribe one page of a printed town register of births, marriages or deaths.
Output plain text only, in English, exactly as printed; no commentary, no Markdown tables.
First line: the table heading as printed (for example "Births Registered in the Town of Amherst, N. H., for the Year Ending December 31, 1910").
Then one line per record, fields separated by " ; " in this form:
Births: date ; place ; child's name ; sex ; father ; mother's maiden name ; residence ; father's occupation ; father's birthplace ; mother's birthplace
Marriages: date ; place ; groom (age, residence, birthplace) ; bride (age, residence, birthplace) ; groom's parents ; bride's parents ; officiant
Deaths: date ; place ; name ; age ; cause ; birthplace ; father ; mother's maiden name
Write "—" for an empty cell and "[?]" for a word you cannot read. Do not guess names.
Ignore the town clerk's signature line."""
COMMON = {"the", "of", "and", "amherst", "registered", "name", "place", "birth", "town", "year"}


def sideways(ocr_text: str) -> bool:
    words = re.findall(r"[A-Za-z]+", ocr_text.lower())
    return sum(word in COMMON for word in words) < 4


def scan_image(identifier: str, index: int, rotate: bool) -> str:
    image = Image.open(io.BytesIO(fetch(f"https://archive.org/download/{identifier}/page/n{index}.jpg")))
    image = image.convert("RGB")
    if rotate:
        image = image.rotate(-90, expand=True)
    image.thumbnail((2200, 2200))
    with io.BytesIO() as output:
        image.save(output, format="JPEG", quality=90)
        return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode()


async def transcribe(client, model: str, url: str) -> tuple[str, int, int, str | None]:
    response = await client.chat.completions.create(
        model=model, max_tokens=6000, temperature=0, reasoning_effort="none",
        messages=[{"role": "system", "content": PROMPT},
                  {"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}]}],
    )
    usage = response.usage
    choice = response.choices[0]
    return ((choice.message.content or "").strip(), usage.prompt_tokens if usage else 0,
            usage.completion_tokens if usage else 0, choice.finish_reason)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("archive-data/.amherst-cache"))
    parser.add_argument("--only", nargs="*", default=[], help="Ключи вида amherst-1911-n51")
    args = parser.parse_args()
    settings = Settings()  # pyright: ignore[reportCallIssue]
    draft = json.loads(DRAFT.read_text(encoding="utf-8")) if DRAFT.exists() else {}
    checked = json.loads(Path(__file__).with_name("amherst-pages.json").read_text(encoding="utf-8"))
    total = 0.0
    async with build_client(settings) as client:
        for suffix, year, indices in VITAL_SCANS:
            identifier = f"annualreportamhe00amhe_{suffix}"
            objects = ET.fromstring(load_ocr(identifier, args.cache)).findall(".//OBJECT")
            for index in indices:
                key = f"amherst-{year}-n{index}"
                if (args.only and key not in args.only) or (not args.only and (key in draft or key in checked)):
                    continue
                rotate = sideways(slide_text(objects[index]))
                text, tokens_in, tokens_out, finish = await transcribe(
                    client, settings.vision_model, scan_image(identifier, index, rotate))
                cost = estimate_cost(settings.vision_model, tokens_in, 0, tokens_out) or 0.0
                total += cost
                draft[key] = {"text": text, "rotated": rotate, "finish_reason": finish, "checked": False}
                DRAFT.write_text(json.dumps(draft, ensure_ascii=False, indent=1), encoding="utf-8")
                EventLog().write("vital_transcription", page=key, input_tokens=tokens_in,
                                 output_tokens=tokens_out, cost_rub=cost)
                print(f"{key}: {len(text)} chars, rotated={rotate}, {finish}, {cost:.2f} ₽", flush=True)
    print(f"total ≈ {total:.2f} ₽")


if __name__ == "__main__":
    asyncio.run(main())
