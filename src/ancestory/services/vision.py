"""Read archival pages and compare observable details in photographs."""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionContentPartParam

from ancestory.constants import VISION_MAX_OUTPUT_TOKENS
from ancestory.utils import read_rule
from ancestory.vision.images import load_photo, load_scan_pages


async def _analyze(
    client: AsyncOpenAI,
    model: str,
    instructions: str,
    images: Sequence[tuple[str, str]],
    on_usage: Callable[[Any], None] | None = None,
) -> str:
    content: list[ChatCompletionContentPartParam] = []
    for label, url in images:
        content.extend(
            (
                {"type": "text", "text": label},
                {"type": "image_url", "image_url": {"url": url}},
            )
        )
    response = await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": instructions},
            {"role": "user", "content": content},
        ],
        max_tokens=VISION_MAX_OUTPUT_TOKENS,
        # Transcription needs output tokens, not hidden reasoning that can exhaust the limit.
        reasoning_effort="none",
    )
    if on_usage is not None:
        on_usage(getattr(response, "usage", None))
    if not response.choices or not (
        text := (response.choices[0].message.content or "").strip()
    ):
        raise ValueError("Визуальная модель вернула пустой результат.")
    if response.choices[0].finish_reason == "length":
        text += "\n\n[Ответ модели обрезан лимитом.]"
    return text


async def read_scan(
    client: AsyncOpenAI,
    model: str,
    path: Path,
    pages: Sequence[int] = (),
    on_usage: Callable[[Any], None] | None = None,
) -> dict[int, str]:
    instructions = read_rule("scan_reader.md")
    return {
        number: await _analyze(
            client, model, instructions, [(f"Страница {number}", url)], on_usage
        )
        for number, url in load_scan_pages(path, pages).items()
    }


async def compare_photos(
    client: AsyncOpenAI, model: str, first: Path, second: Path
) -> str:
    return await _analyze(
        client,
        model,
        read_rule("photo_comparison.md"),
        [("Фото 1", load_photo(first)), ("Фото 2", load_photo(second))],
    )
