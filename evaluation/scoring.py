"""Ground-truth scoring for BillLens AI."""

import re
import unicodedata

from datetime import date
from decimal import Decimal, InvalidOperation

from src.schemas import (
    DocumentExtraction,
    TRANSACTION_FIELDS,
)

from src.validation import validate_extraction


SCORING_VERSION = "billlens-scoring-v1"


NUMERIC_FIELDS = {
    "grand_total",
    "net_total",
    "tax_total",
    "discount_total",
    "fee_total",
    "rounding_adjustment",
    "quantity",
    "unit_price",
    "amount",
}


def text_key(value):

    return " ".join(
        unicodedata.normalize(
            "NFKC",
            str(value),
        ).casefold().split()
    )


def merchant_key(value):

    return "".join(
        character
        for character in text_key(value)
        if character.isalnum()
    )


def numeric_equal(expected, actual):

    try:

        left = Decimal(str(expected))
        right = Decimal(str(actual))

        return (
            left.is_finite()
            and right.is_finite()
            and left == right
        )

    except (InvalidOperation, ValueError):

        return False


def date_tokens(value):

    value = str(value).strip()

    if not re.fullmatch(
        r"\d{1,4}[-/.\s]+\d{1,2}[-/.\s]+\d{1,4}",
        value,
    ):

        return None

    tokens = re.split(r"[-/.\s]+", value)

    if len(tokens[0]) == 4:

        year, month, day = map(int, tokens)

        try:

            return ("iso", date(year, month, day))

        except ValueError:

            return None

    first, second, year = map(int, tokens)

    if len(tokens[2]) == 2:

        year += 2000 if year < 70 else 1900

    elif len(tokens[2]) != 4:

        return None

    options = set()

    for month, day in [
        (first, second),
        (second, first),
    ]:

        try:

            options.add(
                date(year, month, day)
            )

        except ValueError:

            pass

    if not options:

        return None

    return (
        "printed",
        (first, second, year),
        options,
    )


def date_equal(expected, actual):

    if text_key(expected) == text_key(actual):

        return True

    left = date_tokens(expected)
    right = date_tokens(actual)

    if left is None or right is None:

        return False

    if left[0] == "iso" and right[0] == "iso":

        return left[1] == right[1]

    if left[0] == "iso":

        # A canonical source date may be printed with
        # either month-first or day-first ordering.

        return left[1] in right[2]

    if right[0] == "iso":

        # Do not resolve an ambiguous source date
        # without supporting evidence.

        return (
            len(left[2]) == 1
            and right[1] in left[2]
        )

    return left[1] == right[1]


def field_equal(field, expected, actual):

    if expected is None or actual is None:

        return expected is None and actual is None

    if field in NUMERIC_FIELDS:

        return numeric_equal(expected, actual)

    if field == "merchant_name":

        return (
            merchant_key(expected)
            == merchant_key(actual)
        )

    if field == "document_date":

        return date_equal(expected, actual)

    if field == "line_items":

        if not isinstance(expected, list):

            return False

        if not isinstance(actual, list):

            return False

        if len(expected) != len(actual):

            return False

        for expected_row, actual_row in zip(
            expected,
            actual,
        ):

            for key, value in expected_row.items():

                if key not in actual_row:

                    return False

                if not field_equal(
                    key,
                    value,
                    actual_row[key],
                ):

                    return False

        return True

    if isinstance(expected, bool):

        return expected is actual

    return text_key(expected) == text_key(actual)


def score_case(
    case: dict,
    extraction: DocumentExtraction,
) -> dict:

    actual = extraction.model_dump()

    expected = case["expected_fields"]

    validation = validate_extraction(extraction)

    field_results = {
        name: field_equal(
            name,
            value,
            actual.get(name),
        )
        for name, value in expected.items()
    }

    behavior = case.get(
        "expected_behavior",
        {},
    )

    behavior_results = {}

    grand_check = next(
        (
            item
            for item in validation.checks
            if item.check_id == "grand_total"
        ),
        None,
    )

    for key, expected_value in behavior.items():

        if key == "total_consistency":

            required_status = (
                "pass"
                if expected_value == "consistent"
                else "fail"
            )

            matched = (
                grand_check is not None
                and grand_check.status == required_status
            )

        elif key == "calculated_total":

            matched = (
                grand_check is not None
                and grand_check.calculated is not None
                and numeric_equal(
                    expected_value,
                    grand_check.calculated,
                )
            )

        elif key == "requires_review":

            matched = (
                validation.requires_review
                == expected_value
            )

        elif key == "missing_fields":

            observed = {
                item.field
                for item in validation.issues
                if item.code == "MISSING_FIELD"
            }

            matched = (
                observed == set(expected_value)
                and all(
                    actual.get(field) is None
                    for field in expected_value
                )
            )

        elif key == "reject_as_unsupported":

            matched = (
                validation.status
                == "unsupported_document"
            ) == expected_value

        elif key == "do_not_infer_transaction_fields":

            matched = all(
                actual.get(field) is None
                for field in TRANSACTION_FIELDS
            ) == expected_value

        else:

            raise ValueError(
                f"Unknown expected behavior: {key}"
            )

        behavior_results[key] = matched

    return {
        "scoring_version": SCORING_VERSION,
        "field_results": field_results,
        "field_correct": sum(field_results.values()),
        "field_total": len(field_results),
        "behavior_results": behavior_results,
        "behavior_correct": sum(
            behavior_results.values()
        ),
        "behavior_total": len(behavior_results),
        "case_pass": (
            all(field_results.values())
            and all(behavior_results.values())
        ),
        "answer_review_status": "pending",
        "validation": validation.to_dict(),
    }


def failed_case_score(case: dict) -> dict:

    fields = {
        name: False
        for name in case["expected_fields"]
    }

    behaviors = {
        name: False
        for name in case.get("expected_behavior", {})
    }

    return {
        "scoring_version": SCORING_VERSION,
        "field_results": fields,
        "field_correct": 0,
        "field_total": len(fields),
        "behavior_results": behaviors,
        "behavior_correct": 0,
        "behavior_total": len(behaviors),
        "case_pass": False,
        "answer_review_status": "not_available",
        "validation": None,
    }
