"""Tests for evaluation scoring correctness."""

from evaluation.scoring import (
    date_equal,
    field_equal,
    failed_case_score,
    score_case,
)

from src.schemas import DocumentExtraction

from pathlib import Path

import json

import pytest


@pytest.mark.parametrize(
    "expected,actual",
    [
        ("1180.0", "1180.00"),
        (1180, "1180.00"),
        ("28.00", "28"),
    ],
)
def test_equivalent_monetary_values(expected, actual):

    assert field_equal(
        "grand_total",
        expected,
        actual,
    )


def test_incorrect_total():

    assert not field_equal(
        "grand_total",
        "1180.00",
        "1200.00",
    )


def test_merchant_normalization():

    assert field_equal(
        "merchant_name",
        "MR. D.I.Y. (M) SDN BHD",
        "MR DIY (M) SDN BHD",
    )


def test_date_equivalence():

    assert date_equal(
        "2023-09-15",
        "15/09/2023",
    )


def test_printed_date_format_equivalence():

    assert date_equal(
        "06-05-16",
        "06/05/2016",
    )


def test_ambiguous_date_not_silently_resolved():

    assert not date_equal(
        "03/04/2023",
        "2023-04-03",
    )


def test_null_expected_value():

    assert field_equal(
        "invoice_number",
        None,
        None,
    )

    assert not field_equal(
        "invoice_number",
        None,
        "INV-001",
    )


def test_line_items():

    expected = [{
        "description": "Office supplies",
        "quantity": 2,
        "unit_price": 50.0,
        "amount": 100.0,
    }]

    actual = [{
        "description": "Office Supplies",
        "quantity": "2.00",
        "unit_price": "50.00",
        "amount": "100.00",
    }]

    assert field_equal(
        "line_items",
        expected,
        actual,
    )

    actual[0]["amount"] = "90.00"

    assert not field_equal(
        "line_items",
        expected,
        actual,
    )


def test_failed_call_not_counted_as_correct():

    case = {
        "expected_fields": {
            "document_type": "other",
            "grand_total": None,
        }
    }

    result = failed_case_score(case)

    assert result["field_correct"] == 0
    assert result["field_total"] == 2
    assert result["case_pass"] is False


def test_actual_saved_development_response():

    manifest = Path(
        "data/private/stage04_review/benchmark_frozen_v1.json"
    )

    saved = Path(
        "data/private/stage07_live/"
        "live_extraction_20261228T144545_926877Z.json"
    )

    if not manifest.exists() or not saved.exists():

        pytest.skip("Local live evidence is unavailable.")

    benchmark = json.loads(
        manifest.read_bytes()
    )

    report = json.loads(
        saved.read_bytes()
    )

    case = next(
        item for item in benchmark["cases"]
        if item["case_id"] == report["case_id"]
    )

    extraction = DocumentExtraction.model_validate(
        report["extraction"]
    )

    result = score_case(
        case,
        extraction,
    )

    assert result["case_pass"] is True

    assert (
        result["field_correct"]
        == result["field_total"]
    )
