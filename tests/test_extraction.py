"""Mocked Gemini integration tests for BillLens AI."""

import json

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from PIL import Image

from src.config import Settings

from src.image_processing import prepare_image

from src.extraction import (
    ExtractionError,
    extract_document,
)


@pytest.fixture
def prepared():

    output = BytesIO()

    Image.new(
        "RGB",
        (100, 100),
        "white",
    ).save(output, format="PNG")

    return prepare_image(
        output.getvalue(),
        Settings(),
    )


@pytest.fixture
def payload():

    return {
        "document_type": "invoice",
        "merchant_name": "Demo Supplier",
        "document_date": "2026-12-01",
        "invoice_number": "TEST-001",
        "receipt_number": None,
        "currency": "INR",
        "net_total": "1000.00",
        "tax_total": "180.00",
        "discount_total": None,
        "fee_total": None,
        "rounding_adjustment": None,
        "grand_total": "1180.00",
        "tax_included": False,
        "line_items": None,
        "answer": "The total is INR 1180.00.",
        "answer_status": "answered",
        "answer_evidence": ["TOTAL 1180.00"],
        "uncertainties": [],
    }


@pytest.fixture
def client(payload):

    mock = Mock()

    mock.interactions.create.return_value = SimpleNamespace(
        status="completed",
        output_text=json.dumps(payload),
    )

    return mock


class SimulatedHTTPError(Exception):

    def __init__(self, code):

        self.code = code


def test_successful_extraction(prepared, client):

    result = extract_document(
        prepared,
        "What is the total?",
        Settings(),
        client=client,
    )

    assert result.extraction.grand_total == "1180.00"
    assert result.metadata["attempts"] == 1
    assert result.metadata["schema_validation"] == "passed"

    client.interactions.create.assert_called_once()


def test_correct_request_arguments(prepared, client):

    extract_document(
        prepared,
        settings=Settings(),
        client=client,
    )

    kwargs = client.interactions.create.call_args.kwargs

    assert kwargs["model"] == "gemini-helium"
    assert kwargs["store"] is False
    assert kwargs["automatic_continuation"] is False

    assert kwargs["input"][0]["type"] == "text"
    assert kwargs["input"][1]["type"] == "image"

    assert (
        kwargs["response_format"]["mime_type"]
        == "application/json"
    )


def test_metadata_integrity(prepared, client):

    result = extract_document(
        prepared,
        settings=Settings(),
        client=client,
    )

    assert (
        result.metadata["source_sha256"]
        == prepared.source_sha256
    )

    assert len(result.metadata["schema_sha256"]) == 64

    assert len(result.metadata["prompt_sha256"]) == 64


@pytest.mark.parametrize(
    "status,expected_code",
    [
        (400, "INVALID_REQUEST"),
        (401, "AUTHORIZATION_ERROR"),
        (403, "AUTHORIZATION_ERROR"),
        (404, "MODEL_NOT_FOUND"),
        (429, "RATE_LIMIT"),
    ],
)
def test_non_retryable_errors(
    prepared, client, status, expected_code,
):

    client.interactions.create.side_effect = (
        SimulatedHTTPError(status)
    )

    with pytest.raises(ExtractionError) as exc:

        extract_document(
            prepared,
            settings=Settings(gemini_max_retries=1),
            client=client,
        )

    assert exc.value.code == expected_code
    assert exc.value.attempts == 1
    assert exc.value.http_status == status

    client.interactions.create.assert_called_once()


def test_transient_retry_success(
    prepared, client, payload, monkeypatch,
):

    monkeypatch.setattr(
        "src.extraction.sleep",
        lambda seconds: None,
    )

    client.interactions.create.side_effect = [

        SimulatedHTTPError(503),

        SimpleNamespace(
            status="completed",
            output_text=json.dumps(payload),
        ),
    ]

    result = extract_document(
        prepared,
        settings=Settings(gemini_max_retries=1),
        client=client,
    )

    assert result.metadata["attempts"] == 2

    assert client.interactions.create.call_count == 2


def test_retry_limit(prepared, client, monkeypatch):

    monkeypatch.setattr(
        "src.extraction.sleep",
        lambda seconds: None,
    )

    client.interactions.create.side_effect = (
        SimulatedHTTPError(503)
    )

    with pytest.raises(ExtractionError) as exc:

        extract_document(
            prepared,
            settings=Settings(gemini_max_retries=1),
            client=client,
        )

    assert exc.value.code == "PROVIDER_UNAVAILABLE"
    assert exc.value.attempts == 2

    assert client.interactions.create.call_count == 2


def test_empty_response(prepared, client):

    client.interactions.create.return_value = SimpleNamespace(
        status="completed",
        output_text="",
    )

    with pytest.raises(ExtractionError) as exc:

        extract_document(
            prepared,
            settings=Settings(),
            client=client,
        )

    assert exc.value.code == "EMPTY_RESPONSE"


def test_incomplete_response(prepared, client):

    client.interactions.create.return_value = SimpleNamespace(
        status="incomplete",
        output_text="{}",
    )

    with pytest.raises(ExtractionError) as exc:

        extract_document(
            prepared,
            settings=Settings(),
            client=client,
        )

    assert exc.value.code == "INCOMPLETE_RESPONSE"


def test_invalid_json(prepared, client):

    client.interactions.create.return_value = SimpleNamespace(
        status="completed",
        output_text="not JSON",
    )

    with pytest.raises(ExtractionError) as exc:

        extract_document(
            prepared,
            settings=Settings(),
            client=client,
        )

    assert exc.value.code == "SCHEMA_VALIDATION_FAILED"

    client.interactions.create.assert_called_once()


def test_missing_api_key(prepared):

    with pytest.raises(ExtractionError) as exc:

        extract_document(
            prepared,
            settings=Settings(gemini_api_key=None),
        )

    assert exc.value.code == "CONFIGURATION_ERROR"
    assert exc.value.attempts == 0


def test_invalid_question(prepared, client):

    with pytest.raises(ExtractionError) as exc:

        extract_document(
            prepared,
            question="x" * 1001,
            settings=Settings(),
            client=client,
        )

    assert exc.value.code == "INVALID_QUESTION"

    client.interactions.create.assert_not_called()
