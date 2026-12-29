"""Offline application integration tests for BillLens AI."""

import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw
from streamlit.testing.v1 import AppTest

from src.config import Settings


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def provider(monkeypatch):

    settings = Settings(
        gemini_api_key="offline-test-key",
        gemini_max_retries=0,
    )

    monkeypatch.setattr(
        "src.config.get_settings",
        lambda: settings,
    )

    payload = {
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
        "line_items": [
            {
                "description": "Test product",
                "quantity": "2",
                "unit_price": "500.00",
                "amount": "1000.00",
            }
        ],
        "answer": "The total is INR 1180.00.",
        "answer_status": "answered",
        "answer_evidence": ["TOTAL 1180.00"],
        "uncertainties": [],
    }

    client = Mock()

    def respond(**kwargs):

        return SimpleNamespace(
            status="completed",
            output_text=json.dumps(payload),
        )

    client.interactions.create.side_effect = respond

    monkeypatch.setattr(
        "src.extraction._create_client",
        lambda settings: client,
    )

    return client, payload


@pytest.fixture
def image_bytes():

    image = Image.new(
        "RGB",
        (600, 400),
        "white",
    )

    draw = ImageDraw.Draw(image)

    draw.multiline_text(
        (20, 20),
        "TEST INVOICE\n"
        "Demo Supplier\n"
        "Invoice TEST-001\n"
        "Subtotal: 1000.00\n"
        "Tax: 180.00\n"
        "TOTAL INR 1180.00",
        fill="black",
    )

    output = BytesIO()

    image.save(
        output,
        format="PNG",
    )

    return output.getvalue()


def start_app():

    app = AppTest.from_file(
        str(ROOT / "app.py"),
        default_timeout=60,
    ).run()

    assert not app.exception

    return app


def upload_image(app, data):

    app.file_uploader[0].set_value(
        ("test_invoice.png", data, "image/png")
    ).run()

    assert not app.exception

    return app


def authorize_and_analyze(app):

    app.checkbox[0].check().run()

    assert not app.button[0].proto.disabled

    app.button[0].click().run()

    assert not app.exception

    return app


def test_consent_required(provider, image_bytes):

    client, _ = provider

    app = upload_image(
        start_app(),
        image_bytes,
    )

    assert app.button[0].proto.disabled

    client.interactions.create.assert_not_called()


def test_successful_application_flow(provider, image_bytes):

    client, _ = provider

    app = authorize_and_analyze(
        upload_image(start_app(), image_bytes)
    )

    assert any(
        "1180.00" in str(metric.value)
        for metric in app.metric
    )

    assert any(
        "validation checks passed" in message.value.lower()
        for message in app.success
    )

    assert len(app.download_button) == 1

    client.interactions.create.assert_called_once()

    args = client.interactions.create.call_args.kwargs

    assert args["input"][0]["type"] == "text"
    assert args["input"][1]["type"] == "image"

    app.run()

    assert not app.exception

    client.interactions.create.assert_called_once()


def test_question_change_invalidates_display(
    provider,
    image_bytes,
):

    client, _ = provider

    app = authorize_and_analyze(
        upload_image(start_app(), image_bytes)
    )

    app.text_area[0].set_value(
        "What is the invoice number?"
    ).run()

    assert not app.exception

    assert len(app.metric) == 0

    client.interactions.create.assert_called_once()


def test_discrepancy_review(provider, image_bytes):

    _, payload = provider

    payload["grand_total"] = "1200.00"

    app = authorize_and_analyze(
        upload_image(start_app(), image_bytes)
    )

    assert any(
        "human review required" in message.value.lower()
        for message in app.warning
    )

    assert any(
        "1200.00" in str(metric.value)
        for metric in app.metric
    )


def test_rate_limit_handling(provider, image_bytes):

    client, _ = provider

    class SimulatedRateLimit(Exception):
        code = 429

    client.interactions.create.side_effect = (
        SimulatedRateLimit("Quota exceeded")
    )

    app = authorize_and_analyze(
        upload_image(start_app(), image_bytes)
    )

    assert any(
        "RATE_LIMIT" in message.value
        for message in app.error
    )

    assert len(app.metric) == 0

    client.interactions.create.assert_called_once()


def test_invalid_image_rejected(provider):

    client, _ = provider

    app = upload_image(
        start_app(),
        b"This is not an image.",
    )

    assert any(
        "INVALID_IMAGE" in message.value
        for message in app.error
    )

    client.interactions.create.assert_not_called()
