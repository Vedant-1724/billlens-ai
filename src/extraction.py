"""Gemini multimodal extraction pipeline for BillLens AI."""

import hashlib
import json

from dataclasses import dataclass
from datetime import datetime, timezone
from time import perf_counter, sleep
from typing import Any

from google import genai
from google.genai import types

from pydantic import ValidationError

from src.config import Settings, get_settings

from src.image_processing import PreparedImage

from src.prompts import (
    PROMPT_VERSION,
    build_prompt,
)

from src.schemas import (
    DocumentExtraction,
    get_response_format,
)


class ExtractionError(RuntimeError):
    """Safe extraction failure for application handling."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        attempts: int = 0,
        http_status: int | None = None,
        error_type: str | None = None,
        retryable: bool = False,
    ):

        super().__init__(message)

        self.code = code
        self.attempts = attempts
        self.http_status = http_status
        self.error_type = error_type
        self.retryable = retryable

    def to_dict(self):

        return {
            "code": self.code,
            "message": str(self),
            "attempts": self.attempts,
            "http_status": self.http_status,
            "error_type": self.error_type,
            "retryable": self.retryable,
        }


@dataclass(frozen=True, slots=True)
class ExtractionRun:

    extraction: DocumentExtraction
    metadata: dict

    def to_dict(self):

        return {
            "extraction": self.extraction.model_dump(
                mode="json"
            ),
            "metadata": self.metadata,
        }


def _sha256(value: str) -> str:

    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


def _http_status(exc: Exception) -> int | None:

    candidates = [
        getattr(exc, "code", None),
        getattr(exc, "status_code", None),
        getattr(
            getattr(exc, "response", None),
            "status_code",
            None,
        ),
    ]

    for value in candidates:

        if str(value).isdigit():

            code = int(value)

            if 100 <= code <= 599:
                return code

    return None


def _classify_error(
    exc: Exception,
    attempts: int,
) -> ExtractionError:

    status = _http_status(exc)
    error_type = type(exc).__name__

    retryable = False

    if status == 429:

        code = "RATE_LIMIT"
        message = "Gemini rate limit or quota exceeded."

    elif status in {401, 403}:

        code = "AUTHORIZATION_ERROR"
        message = "Gemini authentication or access failed."

    elif status == 404:

        code = "MODEL_NOT_FOUND"
        message = "The configured Gemini model is unavailable."

    elif status == 400:

        code = "INVALID_REQUEST"
        message = "Gemini rejected the extraction request."

    elif status in {408, 500, 502, 503, 504}:

        code = "PROVIDER_UNAVAILABLE"
        message = "Gemini temporarily failed to process the request."
        retryable = True

    elif (
        isinstance(exc, (TimeoutError, ConnectionError))
        or "Timeout" in error_type
        or "ConnectionError" in error_type
    ):

        code = "TRANSPORT_ERROR"
        message = "The Gemini connection failed or timed out."
        retryable = True

    else:

        code = "PROVIDER_ERROR"
        message = "Gemini could not complete the extraction."

    return ExtractionError(
        code,
        message,
        attempts=attempts,
        http_status=status,
        error_type=error_type,
        retryable=retryable,
    )


def _create_client(settings: Settings):

    return genai.Client(
        api_key=settings.require_api_key(),
        http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(
                attempts=1,
            ),
        ),
    )


def extract_document(
    image: PreparedImage,
    question: str | None = None,
    settings: Settings | None = None,
    *,
    client: Any = None,
) -> ExtractionRun:

    settings = settings or get_settings()

    try:

        prompt = build_prompt(question)

    except (ValueError, TypeError) as exc:

        raise ExtractionError(
            "INVALID_QUESTION",
            "The supplied question is invalid.",
        ) from exc

    response_format = get_response_format()

    schema_text = json.dumps(
        response_format["schema"],
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    owned_client = client is None

    if owned_client:

        try:

            client = _create_client(settings)

        except Exception as exc:

            raise ExtractionError(
                "CONFIGURATION_ERROR",
                "Unable to initialize the Gemini client.",
                error_type=type(exc).__name__,
            ) from exc

    started = perf_counter()

    attempts = 0

    try:

        for attempt in range(
            1, settings.gemini_max_retries + 2
        ):

            attempts = attempt

            try:

                interaction = client.interactions.create(
                    model=settings.gemini_model,
                    input=[
                        {
                            "type": "text",
                            "text": prompt,
                        },
                        image.to_gemini_part(),
                    ],
                    response_format=response_format,
                    timeout=settings.gemini_timeout_seconds,
                    store=False,
                    automatic_continuation=False,
                )

            except Exception as exc:

                error = _classify_error(
                    exc,
                    attempts,
                )

                if (
                    error.retryable
                    and attempt <= settings.gemini_max_retries
                ):

                    sleep(
                        min(2 ** (attempt - 1), 4)
                    )

                    continue

                raise error from exc

            status = getattr(
                interaction,
                "status",
                None,
            )

            status = getattr(status, "value", status)

            if status is not None and status != "completed":

                raise ExtractionError(
                    "INCOMPLETE_RESPONSE",
                    "Gemini did not finish the extraction.",
                    attempts=attempts,
                )

            raw = getattr(
                interaction,
                "output_text",
                None,
            )

            if not isinstance(raw, str) or not raw.strip():

                raise ExtractionError(
                    "EMPTY_RESPONSE",
                    "Gemini returned no structured response.",
                    attempts=attempts,
                )

            try:

                extraction = (
                    DocumentExtraction.model_validate_json(raw)
                )

            except ValidationError as exc:

                raise ExtractionError(
                    "SCHEMA_VALIDATION_FAILED",
                    "Gemini returned an invalid structured response.",
                    attempts=attempts,
                    error_type=type(exc).__name__,
                ) from exc

            metadata = {
                "timestamp": datetime.now(
                    timezone.utc
                ).isoformat(),

                "model": settings.gemini_model,

                "prompt_version": PROMPT_VERSION,

                "prompt_sha256": _sha256(prompt),

                "schema_sha256": _sha256(schema_text),

                "source_sha256": image.source_sha256,

                "processed_sha256": image.processed_sha256,

                "image_width": image.width,

                "image_height": image.height,

                "image_encoding": image.encoding,

                "mime_type": image.mime_type,

                "processed_size_bytes": (
                    image.processed_size_bytes
                ),

                "attempts": attempts,

                "duration_seconds": round(
                    perf_counter() - started,
                    3,
                ),

                "schema_validation": "passed",
            }

            return ExtractionRun(
                extraction=extraction,
                metadata=metadata,
            )

        raise ExtractionError(
            "RETRY_LIMIT_REACHED",
            "The configured retry limit was reached.",
            attempts=attempts,
        )

    finally:

        if owned_client and client is not None:

            try:
                client.close()
            except Exception:
                pass
