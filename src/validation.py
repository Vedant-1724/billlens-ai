"""Deterministic validation and uncertainty handling."""

from dataclasses import asdict, dataclass
from decimal import Decimal, localcontext

from src.schemas import DocumentExtraction


DEFAULT_TOLERANCE = Decimal("0.01")


@dataclass(frozen=True)
class ValidationIssue:

    code: str
    field: str
    severity: str
    message: str


@dataclass(frozen=True)
class ArithmeticCheck:

    check_id: str
    status: str

    observed: str | None
    calculated: str | None
    difference: str | None

    detail: str


@dataclass(frozen=True)
class ValidationReport:

    status: str
    requires_review: bool

    checks: tuple[ArithmeticCheck, ...]
    issues: tuple[ValidationIssue, ...]

    tolerance: str

    def to_dict(self):

        result = asdict(self)

        result["passed_checks"] = sum(
            check.status == "pass"
            for check in self.checks
        )

        result["failed_checks"] = sum(
            check.status == "fail"
            for check in self.checks
        )

        result["skipped_checks"] = sum(
            check.status == "skipped"
            for check in self.checks
        )

        return result


def _number(value: str | None):

    return (
        Decimal(value)
        if value is not None
        else None
    )


def _text(value: Decimal | None):

    return (
        format(value, "f")
        if value is not None
        else None
    )


def validate_extraction(
    document: DocumentExtraction,
    tolerance: Decimal = DEFAULT_TOLERANCE,
) -> ValidationReport:

    if not tolerance.is_finite() or tolerance < 0:

        raise ValueError(
            "Arithmetic tolerance must be finite and non-negative."
        )

    issues = []
    checks = []

    def issue(code, field, severity, message):

        issues.append(
            ValidationIssue(
                code=code,
                field=field,
                severity=severity,
                message=message,
            )
        )

    def skip(check_id, detail):

        checks.append(
            ArithmeticCheck(
                check_id=check_id,
                status="skipped",
                observed=None,
                calculated=None,
                difference=None,
                detail=detail,
            )
        )

    def compare(
        check_id,
        observed,
        calculated,
        failure_code,
        failure_message,
    ):

        with localcontext() as context:

            context.prec = 64

            difference = observed - calculated

            passed = abs(difference) <= tolerance

        checks.append(
            ArithmeticCheck(
                check_id=check_id,
                status="pass" if passed else "fail",
                observed=_text(observed),
                calculated=_text(calculated),
                difference=_text(difference),
                detail=(
                    "Values agree within tolerance."
                    if passed
                    else failure_message
                ),
            )
        )

        if not passed:

            issue(
                failure_code,
                check_id,
                "error",
                failure_message,
            )

    def finish(status=None):

        if status is None:

            requires_review = any(
                item.severity in {"warning", "error"}
                for item in issues
            )

            status = (
                "review_required"
                if requires_review
                else "checks_passed"
            )

        else:

            requires_review = (
                status == "review_required"
            )

        return ValidationReport(
            status=status,
            requires_review=requires_review,
            checks=tuple(checks),
            issues=tuple(issues),
            tolerance=_text(tolerance),
        )

    # Step 1: Document classification.

    if document.document_type == "other":

        issue(
            "UNSUPPORTED_DOCUMENT",
            "document_type",
            "info",
            "The image is not a supported receipt or invoice.",
        )

        return finish("unsupported_document")

    if document.document_type == "unclear":

        issue(
            "DOCUMENT_TYPE_UNCLEAR",
            "document_type",
            "warning",
            "Document classification requires human review.",
        )

        return finish("review_required")

    # Step 2: Required document information.

    required_fields = [
        "merchant_name",
        "document_date",
        "currency",
        "grand_total",
    ]

    if document.document_type == "invoice":

        required_fields.append(
            "invoice_number"
        )

    for name in required_fields:

        if getattr(document, name) is None:

            issue(
                "MISSING_FIELD",
                name,
                "warning",
                f"Important field is unavailable: {name}.",
            )

    # Step 3: Model-reported uncertainty.

    for uncertainty in document.uncertainties:

        derived = uncertainty.reason == "derived"

        issue(
            "DERIVED_VALUE" if derived else "MODEL_UNCERTAINTY",
            uncertainty.field,
            "info" if derived else "warning",
            f"{uncertainty.reason}: {uncertainty.detail}",
        )

    if document.answer_status != "answered":

        issue(
            "ANSWER_INCOMPLETE",
            "answer",
            "warning",
            "The document question was not fully answerable.",
        )

    elif not document.answer_evidence:

        issue(
            "MISSING_ANSWER_EVIDENCE",
            "answer",
            "warning",
            "No supporting document text was returned.",
        )

    # Step 4: Validate individual line items.

    partial_line_checks = 0

    if document.line_items:

        for index, item in enumerate(document.line_items):

            check_id = f"line_items[{index}].amount"

            quantity = _number(item.quantity)
            unit_price = _number(item.unit_price)
            amount = _number(item.amount)

            if any(
                value is None
                for value in [quantity, unit_price, amount]
            ):

                partial_line_checks += 1

                skip(
                    check_id,
                    "Quantity, unit price or amount is missing.",
                )

                continue

            with localcontext() as context:

                context.prec = 64

                calculated = quantity * unit_price

            compare(
                check_id,
                amount,
                calculated,
                "LINE_ITEM_MISMATCH",
                "Printed line amount differs from "
                "quantity multiplied by unit price. "
                "Review possible adjustments.",
            )

        if partial_line_checks:

            issue(
                "PARTIAL_LINE_ITEM_CHECKS",
                "line_items",
                "warning",
                f"{partial_line_checks} line-item calculations "
                "could not be verified.",
            )

    else:

        skip(
            "line_items",
            "No reliable line-item list is available.",
        )

    # Step 5: Establish arithmetic inputs.

    subtotal = _number(document.net_total)
    tax = _number(document.tax_total)

    discount = (
        _number(document.discount_total)
        or Decimal("0")
    )

    fees = (
        _number(document.fee_total)
        or Decimal("0")
    )

    rounding = (
        _number(document.rounding_adjustment)
        or Decimal("0")
    )

    total = _number(document.grand_total)

    adjustments_ambiguous = (
        discount != 0 or fees != 0
    )

    # Step 6: Validate the line-item subtotal.

    if (
        document.line_items
        and subtotal is not None
        and document.tax_included is False
        and not adjustments_ambiguous
        and all(
            item.amount is not None
            for item in document.line_items
        )
    ):

        line_sum = sum(
            (
                _number(item.amount)
                for item in document.line_items
            ),
            Decimal("0"),
        )

        compare(
            "line_items_sum",
            subtotal,
            line_sum,
            "SUBTOTAL_MISMATCH",
            "The available line amounts do not sum "
            "to the printed subtotal.",
        )

    else:

        skip(
            "line_items_sum",
            "Insufficient comparable line-item data "
            "or ambiguous subtotal treatment.",
        )

    # Step 7: Validate final payable amount.

    unavailable_reason = None

    if subtotal is None or tax is None or total is None:

        unavailable_reason = (
            "Subtotal, tax or grand total is missing."
        )

    elif document.tax_included is not False:

        unavailable_reason = (
            "Tax treatment is inclusive or unclear. "
            "The total cannot be checked without "
            "risking double-counting tax."
        )

    elif adjustments_ambiguous:

        unavailable_reason = (
            "Discounts or fees may already be reflected "
            "in the subtotal. Their treatment requires review."
        )

    if unavailable_reason:

        skip(
            "grand_total",
            unavailable_reason,
        )

        issue(
            "TOTAL_CHECK_UNAVAILABLE",
            "grand_total",
            "warning",
            unavailable_reason,
        )

    else:

        calculated_total = (
            subtotal + tax + rounding
        )

        compare(
            "grand_total",
            total,
            calculated_total,
            "TOTAL_MISMATCH",
            "Printed total differs from subtotal "
            "plus tax and rounding. Review for "
            "missing adjustments or document errors.",
        )

    return finish()
