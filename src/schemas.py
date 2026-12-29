"""Structured response schemas for BillLens AI."""

import re

from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


DocumentType = Literal[
    "receipt",
    "invoice",
    "other",
    "unclear",
]


TRANSACTION_FIELDS = (
    "merchant_name",
    "document_date",
    "invoice_number",
    "receipt_number",
    "currency",
    "net_total",
    "tax_total",
    "discount_total",
    "fee_total",
    "rounding_adjustment",
    "grand_total",
    "tax_included",
    "line_items",
)


def validate_decimal_text(value: str | None):

    if value is None:
        return None

    if not re.fullmatch(
        r"-?\d{1,15}(?:\.\d{1,6})?",
        value,
    ):

        raise ValueError(
            "Use a decimal string without currency "
            "symbols or thousands separators."
        )

    return value


def validate_optional_text(value: str | None):

    if value is None:
        return None

    if not value.strip():

        raise ValueError("Empty text must be null.")

    if len(value) > 512:

        raise ValueError("Text field is too long.")

    if value.casefold() in {
        "none",
        "null",
        "n/a",
        "unknown",
        "not provided",
        "not available",
    }:

        raise ValueError(
            "Missing or unknown values must be null."
        )

    return value


class StrictModel(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
        hide_input_in_errors=True,
    )


class LineItem(StrictModel):

    description: str | None

    quantity: str | None

    unit_price: str | None

    amount: str | None

    @field_validator("description")
    @classmethod
    def check_description(cls, value):

        return validate_optional_text(value)

    @field_validator(
        "quantity",
        "unit_price",
        "amount",
    )
    @classmethod
    def check_decimal(cls, value):

        return validate_decimal_text(value)


class FieldUncertainty(StrictModel):

    field: str = Field(
        description="Affected extraction field or line-item field."
    )

    reason: Literal[
        "missing",
        "unreadable",
        "ambiguous",
        "conflicting",
        "derived",
    ]

    detail: str

    @field_validator("field")
    @classmethod
    def check_field(cls, value):

        allowed = set(TRANSACTION_FIELDS) | {
            "document_type",
            "answer",
        }

        if value in allowed:
            return value

        if re.fullmatch(
            r"line_items\[\d+\]\."
            r"(description|quantity|unit_price|amount)",
            value,
        ):
            return value

        raise ValueError(
            "Unknown uncertainty field."
        )

    @field_validator("detail")
    @classmethod
    def check_detail(cls, value):

        if not value.strip() or len(value) > 500:

            raise ValueError(
                "Uncertainty explanation is invalid."
            )

        return value


class DocumentExtraction(StrictModel):

    document_type: DocumentType

    merchant_name: str | None

    document_date: str | None = Field(
        description="Transaction or issue date as printed."
    )

    invoice_number: str | None

    receipt_number: str | None

    currency: str | None = Field(
        description="Currency code when unambiguously identifiable."
    )

    net_total: str | None = Field(
        description="Printed subtotal before tax."
    )

    tax_total: str | None

    discount_total: str | None

    fee_total: str | None

    rounding_adjustment: str | None

    grand_total: str | None = Field(
        description="Final printed total, even if inconsistent."
    )

    tax_included: bool | None

    line_items: list[LineItem] | None

    answer: str

    answer_status: Literal[
        "answered",
        "partial",
        "unanswerable",
    ]

    answer_evidence: list[str]

    uncertainties: list[FieldUncertainty]

    @field_validator(
        "merchant_name",
        "document_date",
        "invoice_number",
        "receipt_number",
    )
    @classmethod
    def check_optional_text(cls, value):

        return validate_optional_text(value)

    @field_validator("currency")
    @classmethod
    def check_currency(cls, value):

        if value is not None:

            if not re.fullmatch(r"[A-Z]{3}", value):

                raise ValueError(
                    "Currency must be a three-letter uppercase code."
                )

        return value

    @field_validator(
        "net_total",
        "tax_total",
        "discount_total",
        "fee_total",
        "rounding_adjustment",
        "grand_total",
    )
    @classmethod
    def check_amount(cls, value):

        return validate_decimal_text(value)

    @field_validator("line_items")
    @classmethod
    def check_line_items(cls, value):

        if value is not None and len(value) > 200:

            raise ValueError(
                "Maximum line-item count exceeded."
            )

        return value

    @field_validator("answer")
    @classmethod
    def check_answer(cls, value):

        if not value.strip() or len(value) > 2000:

            raise ValueError(
                "Response answer is empty or too long."
            )

        return value

    @field_validator("answer_evidence")
    @classmethod
    def check_evidence(cls, value):

        if len(value) > 8:

            raise ValueError(
                "Too many evidence entries."
            )

        for item in value:

            if not item.strip() or len(item) > 180:

                raise ValueError(
                    "Invalid evidence entry."
                )

        return value

    @field_validator("uncertainties")
    @classmethod
    def check_uncertainties(cls, value):

        if len(value) > 100:

            raise ValueError(
                "Too many uncertainty entries."
            )

        return value

    @model_validator(mode="after")
    def check_document_consistency(self):

        if self.document_type == "other":

            if any(
                getattr(self, name) is not None
                for name in TRANSACTION_FIELDS
            ):

                raise ValueError(
                    "Unsupported documents must not contain "
                    "invented transaction fields."
                )

        return self

    @property
    def uncertain_fields(self) -> list[str]:

        return list(
            dict.fromkeys(
                issue.field
                for issue in self.uncertainties
            )
        )


def get_response_format() -> dict:

    return {
        "type": "text",
        "mime_type": "application/json",
        "schema": DocumentExtraction.model_json_schema(),
    }
