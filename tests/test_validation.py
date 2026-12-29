"""Tests for independent arithmetic and review decisions."""

import pytest

from src.schemas import (
    DocumentExtraction,
    TRANSACTION_FIELDS,
)

from src.validation import validate_extraction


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


def validate(payload):

    return validate_extraction(
        DocumentExtraction.model_validate(payload)
    )


def codes(report):

    return {
        issue.code for issue in report.issues
    }


def test_consistent_invoice(payload):

    result = validate(payload)

    assert result.status == "checks_passed"
    assert result.requires_review is False

    assert result.to_dict()["passed_checks"] == 3


def test_total_mismatch(payload):

    payload["grand_total"] = "1200.00"

    result = validate(payload)

    assert result.requires_review
    assert "TOTAL_MISMATCH" in codes(result)

    check = next(
        c for c in result.checks
        if c.check_id == "grand_total"
    )

    assert check.observed == "1200.00"
    assert check.calculated == "1180.00"
    assert check.difference == "20.00"


def test_missing_invoice_number(payload):

    payload["invoice_number"] = None

    result = validate(payload)

    assert result.requires_review
    assert "MISSING_FIELD" in codes(result)


def test_missing_currency(payload):

    payload["currency"] = None

    result = validate(payload)

    assert result.requires_review


def test_model_uncertainty(payload):

    payload["uncertainties"] = [{
        "field": "merchant_name",
        "reason": "unreadable",
        "detail": "Merchant heading is faded.",
    }]

    result = validate(payload)

    assert result.requires_review
    assert "MODEL_UNCERTAINTY" in codes(result)


def test_derived_value_disclosed(payload):

    payload["uncertainties"] = [{
        "field": "tax_total",
        "reason": "derived",
        "detail": "Combined explicitly displayed tax amounts.",
    }]

    result = validate(payload)

    assert "DERIVED_VALUE" in codes(result)
    assert result.requires_review is False


def test_tax_included_skips_total(payload):

    payload["tax_included"] = True

    result = validate(payload)

    assert result.requires_review
    assert "TOTAL_CHECK_UNAVAILABLE" in codes(result)
    assert "TOTAL_MISMATCH" not in codes(result)


def test_unknown_tax_treatment(payload):

    payload["tax_included"] = None

    result = validate(payload)

    assert "TOTAL_CHECK_UNAVAILABLE" in codes(result)


@pytest.mark.parametrize(
    "field",
    ["discount_total", "fee_total"],
)
def test_ambiguous_adjustment_treatment(payload, field):

    payload[field] = "50.00"

    result = validate(payload)

    assert result.requires_review
    assert "TOTAL_CHECK_UNAVAILABLE" in codes(result)
    assert "TOTAL_MISMATCH" not in codes(result)


def test_line_item_mismatch(payload):

    payload["line_items"][0]["amount"] = "900.00"

    result = validate(payload)

    assert result.requires_review
    assert "LINE_ITEM_MISMATCH" in codes(result)
    assert "SUBTOTAL_MISMATCH" in codes(result)


def test_incomplete_line_item(payload):

    payload["line_items"][0]["unit_price"] = None

    result = validate(payload)

    assert "PARTIAL_LINE_ITEM_CHECKS" in codes(result)


def test_rounding_adjustment(payload):

    payload["rounding_adjustment"] = "0.02"
    payload["grand_total"] = "1180.02"

    result = validate(payload)

    assert result.status == "checks_passed"


def test_tolerance_boundary(payload):

    payload["grand_total"] = "1180.01"

    result = validate(payload)

    assert "TOTAL_MISMATCH" not in codes(result)


def test_missing_total_inputs(payload):

    payload["tax_total"] = None

    result = validate(payload)

    assert result.requires_review
    assert "TOTAL_CHECK_UNAVAILABLE" in codes(result)


def test_incomplete_answer(payload):

    payload["answer_status"] = "partial"

    result = validate(payload)

    assert result.requires_review
    assert "ANSWER_INCOMPLETE" in codes(result)


def test_unsupported_document(payload):

    payload["document_type"] = "other"

    for field in TRANSACTION_FIELDS:

        payload[field] = None

    payload["answer"] = "Not a receipt or invoice."
    payload["answer_evidence"] = []

    result = validate(payload)

    assert result.status == "unsupported_document"
    assert result.to_dict()["passed_checks"] == 0


def test_unclear_document(payload):

    payload["document_type"] = "unclear"

    result = validate(payload)

    assert result.requires_review
    assert "DOCUMENT_TYPE_UNCLEAR" in codes(result)


def test_printed_total_is_not_modified(payload):

    payload["grand_total"] = "1200.00"

    document = DocumentExtraction.model_validate(payload)

    validate_extraction(document)

    assert document.grand_total == "1200.00"
