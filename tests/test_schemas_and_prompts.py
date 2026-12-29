"""Offline tests for structured extraction and prompts."""

import json

import pytest

from pydantic import ValidationError

from src.schemas import (
    DocumentExtraction,
    TRANSACTION_FIELDS,
    get_response_format,
)

from src.prompts import (
    DEFAULT_QUESTION,
    MAX_QUESTION_LENGTH,
    PROMPT_VERSION,
    PROMPT_BASES,
    BASE_PROMPT_V1,
    build_prompt,
)


@pytest.fixture
def payload():

    return {
        "document_type": "invoice",
        "merchant_name": "Demo Supplies",
        "document_date": "2026-12-01",
        "invoice_number": "INV-001",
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
                "description": "Demo product",
                "quantity": "2",
                "unit_price": "500.00",
                "amount": "1000.00",
            }
        ],
        "answer": "The payable amount is INR 1180.00.",
        "answer_status": "answered",
        "answer_evidence": ["TOTAL 1180.00"],
        "uncertainties": [],
    }


def test_valid_invoice(payload):

    result = DocumentExtraction.model_validate_json(
        json.dumps(payload)
    )

    assert result.document_type == "invoice"
    assert result.grand_total == "1180.00"
    assert result.line_items[0].quantity == "2"


def test_valid_receipt(payload):

    payload["document_type"] = "receipt"
    payload["invoice_number"] = None
    payload["receipt_number"] = "REC-001"

    result = DocumentExtraction.model_validate(payload)

    assert result.receipt_number == "REC-001"


def test_invalid_document_type(payload):

    payload["document_type"] = "invalid"

    with pytest.raises(ValidationError):

        DocumentExtraction.model_validate(payload)


def test_missing_required_key(payload):

    del payload["grand_total"]

    with pytest.raises(ValidationError):

        DocumentExtraction.model_validate(payload)


def test_extra_field_rejected(payload):

    payload["invented_field"] = "not allowed"

    with pytest.raises(ValidationError):

        DocumentExtraction.model_validate(payload)


@pytest.mark.parametrize(
    "amount",
    [1180.0, "1,180.00", "INR 1180", "NaN"],
)
def test_invalid_monetary_values(payload, amount):

    payload["grand_total"] = amount

    with pytest.raises(ValidationError):

        DocumentExtraction.model_validate(payload)


def test_invalid_currency(payload):

    payload["currency"] = "RM"

    with pytest.raises(ValidationError):

        DocumentExtraction.model_validate(payload)


def test_missing_invoice_number(payload):

    payload["invoice_number"] = None

    payload["uncertainties"] = [{
        "field": "invoice_number",
        "reason": "missing",
        "detail": "No invoice number is visible.",
    }]

    payload["answer_status"] = "unanswerable"

    result = DocumentExtraction.model_validate(payload)

    assert result.invoice_number is None

    assert "invoice_number" in result.uncertain_fields


def test_inconsistent_total_preserved(payload):

    payload["grand_total"] = "1200.00"

    result = DocumentExtraction.model_validate(payload)

    assert result.grand_total == "1200.00"


def test_unsupported_document(payload):

    payload["document_type"] = "other"

    for name in TRANSACTION_FIELDS:
        payload[name] = None

    payload["answer"] = "This is not a receipt or invoice."

    payload["answer_evidence"] = []

    result = DocumentExtraction.model_validate(payload)

    assert result.merchant_name is None
    assert result.grand_total is None


def test_unsupported_document_with_hallucination(payload):

    payload["document_type"] = "other"

    with pytest.raises(ValidationError):

        DocumentExtraction.model_validate(payload)


def test_invalid_uncertainty_field(payload):

    payload["uncertainties"] = [{
        "field": "invented_field",
        "reason": "missing",
        "detail": "Unknown field.",
    }]

    with pytest.raises(ValidationError):

        DocumentExtraction.model_validate(payload)


def test_line_item_uncertainty(payload):

    payload["uncertainties"] = [{
        "field": "line_items[0].amount",
        "reason": "ambiguous",
        "detail": "The digits are partially obscured.",
    }]

    result = DocumentExtraction.model_validate(payload)

    assert "line_items[0].amount" in result.uncertain_fields


def test_response_format():

    result = get_response_format()

    assert result["type"] == "text"
    assert result["mime_type"] == "application/json"

    schema = result["schema"]

    assert "document_type" in schema["properties"]

    assert "line_items" in schema["required"]

    assert schema["additionalProperties"] is False


def test_default_prompt():

    assert DEFAULT_QUESTION in build_prompt()


def test_custom_question():

    question = "What is the invoice number?"

    prompt = build_prompt(question)

    assert json.dumps(question) in prompt


def test_empty_question_uses_default():

    assert DEFAULT_QUESTION in build_prompt("   ")


def test_question_length_limit():

    with pytest.raises(ValueError):

        build_prompt("x" * (MAX_QUESTION_LENGTH + 1))


def test_prompt_version():

    assert PROMPT_VERSION in PROMPT_BASES
    assert build_prompt().startswith(
        PROMPT_BASES[PROMPT_VERSION]
    )



def test_baseline_prompt_preserved():

    import hashlib

    digest = hashlib.sha256(
        BASE_PROMPT_V1.encode("utf-8")
    ).hexdigest()

    assert digest == (
        "93282f6c889df56f6cfa77ffd186265177"
        "cf24396c08a186985c21a533154484"
    )


def test_refined_prompt_rules():

    prompt = build_prompt(
        version="billlens-extraction-v2"
    )

    assert "calendar date only" in prompt
    assert "registered or legal business name" in prompt
    assert "completed point-of-sale transaction" in prompt


def test_prompt_versions_are_distinct():

    assert build_prompt(
        version="billlens-extraction-v1"
    ) != build_prompt(
        version="billlens-extraction-v2"
    )


def test_unknown_prompt_version():

    with pytest.raises(ValueError):
        build_prompt(version="invalid-version")
