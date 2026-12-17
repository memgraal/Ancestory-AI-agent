"""Yandex AI Studio integration for OpenAI Agents SDK."""

from agents import OpenAIChatCompletionsModel
from openai import AsyncOpenAI

from ancestory.config import Settings
from ancestory.constants import (
    YANDEX_API_BASE_URL,
    YANDEX_MAX_RETRIES,
    YANDEX_REQUEST_TIMEOUT_SECONDS,
)


def build_client(settings: Settings) -> AsyncOpenAI:
    return AsyncOpenAI(
        api_key=settings.api_key.get_secret_value(),
        project=settings.folder_id,
        base_url=YANDEX_API_BASE_URL,
        timeout=YANDEX_REQUEST_TIMEOUT_SECONDS,
        max_retries=YANDEX_MAX_RETRIES,
    )


def build_model(
    settings: Settings, client: AsyncOpenAI, model: str | None = None
) -> OpenAIChatCompletionsModel:
    return OpenAIChatCompletionsModel(
        model=model or settings.model, openai_client=client
    )


async def check_config(settings: Settings) -> None:
    """Check that the client and model can be initialized locally."""
    async with build_client(settings) as client:
        build_model(settings, client)
