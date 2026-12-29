"""Centralized configuration management for BillLens AI."""

import os
from pathlib import Path
from typing import Mapping

from dotenv import dotenv_values
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseModel):
    """Validated application settings."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        str_strip_whitespace=True,
        hide_input_in_errors=True,
    )

    gemini_api_key: SecretStr | None = Field(
        default=None,
        repr=False,
        exclude=True,
    )

    gemini_model: str = Field(
        default="gemini-helium",
        min_length=1,
    )

    gemini_timeout_seconds: int = Field(
        default=90,
        ge=5,
        le=300,
    )

    gemini_max_retries: int = Field(
        default=1,
        ge=0,
        le=3,
    )

    max_image_size_mb: int = Field(
        default=10,
        ge=1,
        le=20,
    )

    max_image_pixels: int = Field(
        default=25_000_000,
        ge=1,
        le=50_000_000,
    )

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def normalize_api_key(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        return value

    @property
    def max_image_size_bytes(self) -> int:
        return self.max_image_size_mb * 1024 * 1024

    def require_api_key(self) -> str:
        """Return the API key only when explicitly needed."""

        if self.gemini_api_key is None:
            raise RuntimeError(
                "GEMINI_API_KEY is not configured."
            )

        return self.gemini_api_key.get_secret_value()


def get_settings(
    env_file: str | Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> Settings:
    """Load application settings without mutating the environment."""

    path = (
        Path(env_file)
        if env_file is not None
        else PROJECT_ROOT / ".env"
    )

    file_values = (
        dotenv_values(path, interpolate=False)
        if path.is_file()
        else {}
    )

    env = (
        os.environ
        if environment is None
        else environment
    )

    field_mapping = {
        "GEMINI_API_KEY": "gemini_api_key",
        "GEMINI_MODEL": "gemini_model",
        "GEMINI_TIMEOUT_SECONDS": "gemini_timeout_seconds",
        "GEMINI_MAX_RETRIES": "gemini_max_retries",
        "MAX_IMAGE_SIZE_MB": "max_image_size_mb",
        "MAX_IMAGE_PIXELS": "max_image_pixels",
    }

    values = {}

    for env_name, field_name in field_mapping.items():
        if env_name in env:
            values[field_name] = env[env_name]

        elif file_values.get(env_name) is not None:
            values[field_name] = file_values[env_name]

    return Settings.model_validate(values)
