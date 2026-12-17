"""Environment settings for Ancestory."""

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from ancestory.constants import (
    TEXT_ENCODING,
    YANDEX_MODEL_PATH,
    YANDEX_VISION_MODEL_PATH,
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding=TEXT_ENCODING,
        env_prefix="YANDEX_",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
        str_strip_whitespace=True,
    )

    api_key: SecretStr = Field(min_length=1)
    folder_id: str = Field(min_length=1)
    budget_rub: float = Field(default=50, validation_alias="ANCESTORY_BUDGET_RUB", ge=0, allow_inf_nan=False)
    model_path: str = Field(default=YANDEX_MODEL_PATH, min_length=1)
    # Cheaper model for the guard and for picking candidate pages.
    fast_model_path: str = Field(default="yandexgpt-lite/latest", min_length=1)
    vision_model_path: str = Field(
        default=YANDEX_VISION_MODEL_PATH, min_length=1
    )

    @field_validator("api_key", mode="before")
    @classmethod
    def strip_api_key(cls, value: object) -> object:
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        return value.strip() if isinstance(value, str) else value

    @property
    def model(self) -> str:
        return f"gpt://{self.folder_id}/{self.model_path}"

    @property
    def fast_model(self) -> str:
        return f"gpt://{self.folder_id}/{self.fast_model_path}"

    @property
    def vision_model(self) -> str:
        return f"gpt://{self.folder_id}/{self.vision_model_path}"
