"""BillLens AI - Streamlit document intelligence application."""

import json

import streamlit as st

from src.config import get_settings
from src.demo import load_demo_catalog, load_saved_example
from src.extraction import ExtractionError, extract_document
from src.image_processing import (
    ImageProcessingError,
    prepare_image,
)
from src.prompts import (
    DEFAULT_QUESTION,
    MAX_QUESTION_LENGTH,
    PROMPT_VERSION,
)
from src.validation import validate_extraction


st.set_page_config(
    page_title="BillLens AI",
    page_icon=":material/receipt_long:",
    layout="wide",
)


def display_value(value):
    if value is None:
        return "Not available"

    if isinstance(value, bool):
        return "Yes" if value else "No"

    return str(value)


def display_amount(value, currency):
    if value is None:
        return "Not available"

    return f"{currency or ''} {value}".strip()


def render_preview(image):

    st.subheader("Document preview")

    st.image(
        image.data,
        width="stretch",
    )

    st.caption(
        f"{image.width} x {image.height} pixels"
        f" | {image.mime_type}"
        f" | {image.processed_size_bytes / 1024:.1f} KB"
    )


def render_results(document, metadata, question, mode):

    report = validate_extraction(document)

    st.subheader("Analysis results")

    if report.status == "unsupported_document":
        st.warning(
            "This image is not a supported financial document."
        )

    elif report.requires_review:
        st.warning(
            "Human review required. Check the flagged information."
        )

    else:
        st.success(
            "Available validation checks passed."
        )

    st.caption(
        "Validation checks numerical consistency. "
        "They do not guarantee extraction accuracy."
    )

    st.text(
        f"Document type: {document.document_type.title()}"
    )

    currency_suffix = (
        f" ({document.currency})"
        if document.currency
        else ""
    )

    totals = st.columns(3)

    amounts = [
        ("Grand total", document.grand_total),
        ("Net total", document.net_total),
        ("Tax", document.tax_total),
    ]

    for column, (label, value) in zip(totals, amounts):

        column.metric(
            f"{label}{currency_suffix}",
            value if value is not None else "N/A",
        )

    overview, items, validation, answer = st.tabs(
        [
            "Overview",
            "Line items",
            "Validation",
            "Question & answer",
        ]
    )

    with overview:

        fields = {
            "Merchant": document.merchant_name,
            "Document date": document.document_date,
            "Invoice number": document.invoice_number,
            "Receipt number": document.receipt_number,
            "Currency": document.currency,
            "Discount": document.discount_total,
            "Additional fees": document.fee_total,
            "Rounding adjustment": document.rounding_adjustment,
            "Tax included": document.tax_included,
        }

        st.dataframe(
            [
                {
                    "Field": label,
                    "Value": display_value(value),
                }
                for label, value in fields.items()
            ],
            hide_index=True,
            width="stretch",
        )

    with items:

        if document.line_items:

            st.dataframe(
                [
                    {
                        "Description": item.description,
                        "Quantity": item.quantity,
                        "Unit price": item.unit_price,
                        "Amount": item.amount,
                    }
                    for item in document.line_items
                ],
                hide_index=True,
                width="stretch",
            )

        else:
            st.info("No readable line items were extracted.")

    with validation:

        counts = report.to_dict()

        columns = st.columns(3)

        columns[0].metric(
            "Passed", counts["passed_checks"]
        )

        columns[1].metric(
            "Failed", counts["failed_checks"]
        )

        columns[2].metric(
            "Skipped", counts["skipped_checks"]
        )

        if report.issues:

            st.subheader("Review issues")

            st.dataframe(
                [
                    {
                        "Field": issue.field,
                        "Severity": issue.severity,
                        "Issue": issue.message,
                    }
                    for issue in report.issues
                ],
                hide_index=True,
                width="stretch",
            )

        if document.uncertainties:

            st.subheader("Model-reported uncertainties")

            st.dataframe(
                [
                    issue.model_dump()
                    for issue in document.uncertainties
                ],
                hide_index=True,
                width="stretch",
            )

        if report.checks:

            st.subheader("Arithmetic checks")

            st.dataframe(
                [
                    {
                        "Check": check.check_id,
                        "Status": check.status,
                        "Printed": check.observed,
                        "Calculated": check.calculated,
                        "Difference": check.difference,
                        "Details": check.detail,
                    }
                    for check in report.checks
                ],
                hide_index=True,
                width="stretch",
            )

    with answer:

        st.markdown("**Question**")
        st.text(question)

        st.markdown("**Answer**")
        st.text(document.answer)

        st.caption(
            f"Answer status: {document.answer_status}"
        )

        if document.answer_evidence:

            st.markdown("**Supporting evidence**")

            for evidence in document.answer_evidence:
                st.text(evidence)

    payload = {
        "mode": mode,
        "question": question,
        "extraction": document.model_dump(mode="json"),
        "metadata": metadata,
        "validation": report.to_dict(),
    }

    with st.expander("Request metadata and structured response"):

        st.json(payload)

    st.download_button(
        label="Download JSON report",
        data=json.dumps(
            payload,
            indent=2,
            ensure_ascii=False,
        ),
        file_name="billlens_report.json",
        mime="application/json",
    )

    st.caption(
        f"Model: {metadata.get('model', 'Unknown')}"
        f" | Duration: {metadata.get('duration_seconds', 'Unknown')}s"
    )


def main():

    st.title("BillLens AI")

    st.caption(
        "Multimodal receipt and invoice intelligence"
    )

    try:
        settings = get_settings()

    except Exception:
        st.error("Invalid application configuration.")
        return

    with st.sidebar:

        st.header("Workspace")

        mode = st.radio(
            "Analysis mode",
            ["Analyze an upload", "Saved example"],
        )

        st.divider()

        st.markdown("**Configured Gemini model**")
        st.text(settings.gemini_model)

        st.caption(
            f"Supported: JPEG, PNG, WebP"
            f" | Maximum: {settings.max_image_size_mb} MB"
        )

        if (
            settings.gemini_api_key is None
            and mode == "Analyze an upload"
        ):
            st.warning("Gemini API key is not configured.")

        st.divider()

        st.caption(
            "Upload only documents you are authorized to analyze."
        )

    left, right = st.columns(
        [1, 1.3],
        gap="large",
    )

    if mode == "Saved example":

        st.info(
            "Saved example: an actual previously generated Gemini "
            "response. No new AI request is made."
        )

        try:

            catalog = load_demo_catalog()

            selection = st.sidebar.selectbox(
                "Select demonstration",
                list(catalog),
            )

            image, document, metadata, question = (
                load_saved_example(
                    catalog[selection],
                    settings,
                )
            )

        except Exception:

            st.warning(
                "The verified local demonstration files "
                "are unavailable or failed integrity checks."
            )

            return

        with left:
            render_preview(image)

        with right:
            render_results(
                document,
                metadata,
                question,
                "saved_example",
            )

        return

    with left:

        st.subheader("Upload a document")

        upload = st.file_uploader(
            "Select a receipt or invoice",
            type=["jpg", "jpeg", "png", "webp"],
        )

        question = st.text_area(
            "Ask a question about the document",
            value=DEFAULT_QUESTION,
            max_chars=MAX_QUESTION_LENGTH,
        )

        question = question.strip() or DEFAULT_QUESTION

        if upload is None:

            with right:
                st.info(
                    "Upload a receipt or invoice to begin."
                )

            return

        try:

            image = prepare_image(
                upload.getvalue(),
                settings,
            )

        except ImageProcessingError as exc:

            st.error(f"{exc.code}: {exc}")
            return

        fingerprint = (
            image.source_sha256,
            image.processed_sha256,
            question,
            settings.gemini_model,
            PROMPT_VERSION,
        )

        consent = st.checkbox(
            "I authorize sending this document to Google Gemini "
            "for analysis.",
            key=f"consent_{image.source_sha256}",
        )

        analyze = st.button(
            "Analyze document",
            type="primary",
            disabled=(
                not consent
                or settings.gemini_api_key is None
            ),
        )

        render_preview(image)

    if (
        analyze
        and consent
        and settings.gemini_api_key is not None
    ):

        st.session_state.pop("billlens_result", None)

        with right:

            try:

                with st.spinner("Analyzing document..."):

                    result = extract_document(
                        image,
                        question,
                        settings,
                    )

                st.session_state["billlens_result"] = (
                    fingerprint,
                    result,
                )

            except ExtractionError as exc:

                st.error(f"{exc.code}: {exc}")

                if exc.retryable:

                    st.info(
                        "The provider may be temporarily unavailable. "
                        "Retry manually when the service recovers."
                    )

            except Exception:

                st.error(
                    "An unexpected application error occurred."
                )

    with right:

        saved = st.session_state.get("billlens_result")

        if saved and saved[0] == fingerprint:

            result = saved[1]

            render_results(
                result.extraction,
                result.metadata,
                question,
                "live",
            )

        elif not analyze:

            st.info(
                "Select Analyze document to generate results."
            )


if __name__ == "__main__":
    main()
