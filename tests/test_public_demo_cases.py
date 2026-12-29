"""End-to-end UI checks for all public demonstrations."""

from pathlib import Path
from unittest.mock import Mock

from streamlit.testing.v1 import AppTest

from src.config import Settings


ROOT = Path(__file__).resolve().parents[1]


def test_all_public_demonstrations(monkeypatch):

    monkeypatch.setattr(
        "src.config.get_settings",
        lambda: Settings(),
    )

    mocked_client = Mock(
        side_effect=AssertionError(
            "Saved examples must not call Gemini."
        )
    )

    monkeypatch.setattr(
        "src.extraction._create_client",
        mocked_client,
    )

    examples = [
        (
            "Consulting invoice (EUR)",
            "5343.00",
            "checks_passed",
        ),
        (
            "Technology invoice (GBP)",
            "3395.00",
            "checks_passed",
        ),
        (
            "Office supplies invoice (INR)",
            "2832.00",
            "checks_passed",
        ),
        (
            "Invoice with inconsistent total (EUR)",
            "1790.00",
            "review_required",
        ),
        (
            "Invoice with missing number (GBP)",
            "270.00",
            "review_required",
        ),
        (
            "Unsupported document - study timetable",
            "N/A",
            "unsupported_document",
        ),
    ]

    app = AppTest.from_file(
        str(ROOT / "app.py"),
        default_timeout=60,
    ).run()

    app.radio[0].set_value(
        "Saved example"
    ).run()

    assert not app.exception

    for label, total, status in examples:

        app.selectbox[0].set_value(label).run()

        assert not app.exception
        assert not app.error

        assert str(app.metric[0].value) == total

        if status == "checks_passed":

            assert any(
                "Available validation checks passed"
                in message.value
                for message in app.success
            )

        elif status == "review_required":

            assert any(
                "Human review required"
                in message.value
                for message in app.warning
            )

        elif status == "unsupported_document":

            assert any(
                "not a supported financial document"
                in message.value
                for message in app.warning
            )

        if label == "Invoice with inconsistent total (EUR)":

            failed = next(
                metric for metric in app.metric
                if metric.label == "Failed"
            )

            assert str(failed.value) == "1"

        print(f"[PASS] {label}")

    mocked_client.assert_not_called()
