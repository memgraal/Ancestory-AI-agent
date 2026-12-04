"""Convert local scans and photos to bounded image inputs."""

from base64 import b64encode
from collections.abc import Sequence
from contextlib import closing
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from pypdfium2 import PdfDocument, PdfiumError

from ancestory.constants import (
    SCAN_MAX_PAGES,
    VISION_JPEG_QUALITY,
    VISION_MAX_IMAGE_EDGE,
    VISION_MAX_INPUT_BYTES,
    VISION_MAX_INPUT_PIXELS,
)


def _check_file(path: Path) -> None:
    if not path.is_file():
        raise ValueError(f"Файл не найден: {path}")
    if path.stat().st_size > VISION_MAX_INPUT_BYTES:
        raise ValueError(f"Файл слишком большой: {path}")


def _image_url(image: Image.Image) -> str:
    edge = (VISION_MAX_IMAGE_EDGE, VISION_MAX_IMAGE_EDGE)
    image.thumbnail(edge)
    with (
        image.convert("RGBA") as rgba,
        Image.new("RGB", rgba.size, "white") as rgb,
    ):
        rgb.paste(rgba, mask=rgba.getchannel("A"))
        with BytesIO() as output:
            rgb.save(output, format="JPEG", quality=VISION_JPEG_QUALITY)
            return (
                "data:image/jpeg;base64,"
                f"{b64encode(output.getvalue()).decode('ascii')}"
            )


def load_photo(path: Path) -> str:
    _check_file(path)
    try:
        with Image.open(path) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"} or getattr(
                image, "is_animated", False
            ):
                raise ValueError(f"Нужен статичный JPG, PNG или WebP: {path}")
            if image.width * image.height > VISION_MAX_INPUT_PIXELS:
                raise ValueError(
                    f"Слишком большое разрешение изображения: {path}"
                )
            with ImageOps.exif_transpose(image) as oriented:
                return _image_url(oriented)
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError(
            f"Не удалось прочитать изображение: {path}"
        ) from error


def _select_pages(total: int, selected: Sequence[int]) -> list[int]:
    if not total:
        raise ValueError("В документе нет страниц.")
    if not selected and total > SCAN_MAX_PAGES:
        raise ValueError(
            f"В документе {total} страниц. "
            f"Выберите до {SCAN_MAX_PAGES} через --page."
        )
    numbers = (
        list(dict.fromkeys(selected))
        if selected
        else list(range(1, total + 1))
    )
    if len(numbers) > SCAN_MAX_PAGES:
        raise ValueError(
            f"За один запуск можно прочитать до {SCAN_MAX_PAGES} страниц."
        )
    if any(number < 1 or number > total for number in numbers):
        raise ValueError(
            f"Номера страниц должны быть в диапазоне от 1 до {total}."
        )
    return numbers


def load_scan_pages(
    path: Path, selected: Sequence[int] = ()
) -> dict[int, str]:
    if path.suffix.lower() != ".pdf":
        return {
            number: load_photo(path) for number in _select_pages(1, selected)
        }

    _check_file(path)
    pages = {}
    try:
        with closing(PdfDocument(path)) as document:
            for number in _select_pages(len(document), selected):
                with closing(document[number - 1]) as page:
                    scale = VISION_MAX_IMAGE_EDGE / max(page.get_size())
                    with (
                        closing(page.render(scale=scale)) as bitmap,
                        bitmap.to_pil() as image,
                    ):
                        pages[number] = _image_url(image)
    except (PdfiumError, OSError) as error:
        raise ValueError(
            f"Не удалось открыть или отрисовать PDF: {path}"
        ) from error
    return pages
