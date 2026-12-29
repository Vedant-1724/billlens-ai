"""Tests for BillLens AI configuration management."""

import pytest
from pydantic import ValidationError

from src.config import get_settings


def test_default_settings(tmp_path):
    settings = get_settings(
        tmp_path / "missing.env",
        environment={},
    )

    assert settings.gemini_model == "gemini-helium"
    assert settings.gemini_timeout_seconds == 90
    assert settings.gemini_max_retries == 1
    assert settings.max_image_size_mb == 10
    assert settings.max_image_pixels == 25_000_000


def test_environment_file_loading(tmp_path):
    env_file = tmp_path / ".env"

    env_file.write_text(
        "GEMINI_API_KEY=test-secret-not-real\n"
        "GEMINI_MODEL=test-vision-model\n"
        "GEMINI_TIMEOUT_SECONDS=120\n",
        encoding="utf-8",
    )

    settings = get_settings(
        env_file,
        environment={},
    )

    assert settings.require_api_key() == "test-secret-not-real"
    assert settings.gemini_model == "test-vision-model"
    assert settings.gemini_timeout_seconds == 120


def test_environment_override(tmp_path):
    env_file = tmp_path / ".env"

    env_file.write_text(
        "GEMINI_MODEL=file-model\n",
        encoding="utf-8",
    )

    settings = get_settings(
        env_file,
        environment={
            "GEMINI_MODEL": "environment-model",
        },
    )

    assert settings.gemini_model == "environment-model"


def test_empty_api_key(tmp_path):
    settings = get_settings(
        tmp_path / "missing.env",
        environment={
            "GEMINI_API_KEY": "   ",
        },
    )

    assert settings.gemini_api_key is None


def test_missing_api_key_rejected_when_required(tmp_path):
    settings = get_settings(
        tmp_path / "missing.env",
        environment={},
    )

    with pytest.raises(RuntimeError):
        settings.require_api_key()


def test_api_key_not_exposed(tmp_path):
    settings = get_settings(
        tmp_path / "missing.env",
        environment={
            "GEMINI_API_KEY": "test-secret-not-real",
        },
    )

    assert "test-secret-not-real" not in repr(settings)
    assert "gemini_api_key" not in settings.model_dump()


def test_image_size_conversion(tmp_path):
    settings = get_settings(
        tmp_path / "missing.env",
        environment={
            "MAX_IMAGE_SIZE_MB": "5",
        },
    )

    assert settings.max_image_size_bytes == 5 * 1024 * 1024


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("GEMINI_TIMEOUT_SECONDS", "0"),
        ("GEMINI_MAX_RETRIES", "-1"),
        ("MAX_IMAGE_SIZE_MB", "0"),
        ("MAX_IMAGE_PIXELS", "0"),
        ("GEMINI_MODEL", " "),
    ],
)
def test_invalid_configuration(
    tmp_path,
    variable,
    value,
):
    with pytest.raises(ValidationError):
        get_settings(
            tmp_path / "missing.env",
            environment={variable: value},
        )
