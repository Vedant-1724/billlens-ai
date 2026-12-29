"""Tests for the public saved-response demonstration."""

import shutil
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from src.config import Settings
from src.demo import load_demo_catalog, load_saved_example


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "label,expected_total",
    [
        ("Consulting invoice (EUR)", "5343.00"),
        ("Technology invoice (GBP)", "3395.00"),
    ],
)
def test_public_example(label, expected_total):

    catalog = load_demo_catalog()

    image, document, metadata, question = (
        load_saved_example(
            catalog[label],
            Settings(),
        )
    )

    assert image.source_sha256 == (
        metadata["source_sha256"]
    )

    assert document.grand_total == expected_total

    assert metadata["schema_validation"] == "passed"

    assert question


def test_modified_response_rejected(tmp_path):

    shutil.copytree(
        ROOT / "data/samples",
        tmp_path / "data/samples",
    )

    shutil.copytree(
        ROOT / "artifacts/sample_outputs",
        tmp_path / "artifacts/sample_outputs",
    )

    catalog = load_demo_catalog(tmp_path)

    case = catalog["Consulting invoice (EUR)"]

    response = tmp_path / case["response_path"]

    response.write_bytes(
        response.read_bytes() + b"\n"
    )

    with pytest.raises(
        ValueError,
        match="response integrity",
    ):

        load_saved_example(
            case,
            Settings(),
            tmp_path,
        )


def test_private_path_rejected():

    catalog = load_demo_catalog()

    case = dict(
        catalog["Consulting invoice (EUR)"]
    )

    case["image_path"] = "data/private/example.jpg"

    with pytest.raises(
        ValueError,
        match="file path",
    ):

        load_saved_example(
            case,
            Settings(),
        )


def test_demo_mode_without_api_key(monkeypatch):

    monkeypatch.setattr(
        "src.config.get_settings",
        lambda: Settings(),
    )

    mocked_client = Mock(
        side_effect=AssertionError(
            "Unexpected live API request."
        )
    )

    monkeypatch.setattr(
        "src.extraction._create_client",
        mocked_client,
    )

    app = AppTest.from_file(
        str(ROOT / "app.py"),
        default_timeout=60,
    ).run()

    assert not app.exception

    app.radio[0].set_value(
        "Saved example"
    ).run()

    assert not app.exception

    assert any(
        "5343.00" in str(metric.value)
        for metric in app.metric
    )

    app.selectbox[0].set_value(
        "Technology invoice (GBP)"
    ).run()

    assert not app.exception

    assert any(
        "3395.00" in str(metric.value)
        for metric in app.metric
    )

    mocked_client.assert_not_called()
