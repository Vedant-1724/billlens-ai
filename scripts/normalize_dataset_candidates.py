"""Normalize source annotations for BillLens AI evaluation."""

import csv
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation

from PIL import Image

from src.config import PROJECT_ROOT


SOURCE_DIR = (
    PROJECT_ROOT / "data" / "private" / "stage04_candidates"
)

OUTPUT_DIR = (
    PROJECT_ROOT / "data" / "private" / "stage04_review"
)


def text_value(value):
    if value is None:
        return None

    value = str(value).strip()
    return value or None


def decimal_value(value):
    """Convert an unambiguous numeric annotation to decimal text."""

    if value is None:
        return None

    value = str(value).strip()

    if not value:
        return None

    # Handle conventional comma-separated thousands.
    if re.fullmatch(
        r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?",
        value,
    ):
        value = value.replace(",", "")

    if not re.fullmatch(
        r"[+-]?\d+(\.\d+)?",
        value,
    ):
        return None

    try:
        number = Decimal(value)

        if not number.is_finite():
            return None

        return format(number, "f")

    except InvalidOperation:
        return None


def normalize_candidate(record):

    image_path = PROJECT_ROOT / record["image_path"]

    expected_parent = (SOURCE_DIR / "images").resolve()

    if image_path.parent.resolve() != expected_parent:
        raise ValueError("Unexpected image location.")

    if not image_path.is_file():
        raise FileNotFoundError("Candidate image missing.")

    actual_hash = hashlib.sha256(
        image_path.read_bytes()
    ).hexdigest()

    if actual_hash != record["sha256"]:
        raise ValueError("Image SHA-256 mismatch.")

    with Image.open(image_path) as image:
        image.verify()

    annotations = record["source_annotations"]

    expected = {}
    warnings = []

    if record["synthetic"]:

        field_map = {
            "merchant_name": "supplier_name",
            "document_date": "document_date",
            "invoice_number": "invoice_number",
            "receipt_number": "receipt_number",
            "currency": "document_currency",
        }

        for target, source in field_map.items():

            value = text_value(annotations.get(source))

            if value is not None:
                expected[target] = value

        numeric_fields = {
            "grand_total": "document_total_amount",
            "net_total": "document_total_net",
            "tax_total": "document_total_tax",
        }

        for target, source in numeric_fields.items():

            raw_value = annotations.get(source)
            value = decimal_value(raw_value)

            if value is not None:
                expected[target] = value

            elif raw_value is not None:
                warnings.append(
                    f"Review numeric annotation: {target}"
                )

        if isinstance(annotations.get("line_items"), list):
            expected["line_items"] = annotations["line_items"]

        provisional_type = (
            "invoice"
            if text_value(annotations.get("invoice_number"))
            else "receipt"
            if text_value(annotations.get("receipt_number"))
            else "unclassified"
        )

        raw_total = annotations.get("document_total_amount")

    else:

        entities = annotations["entities"]

        if isinstance(entities, str):
            entities = json.loads(entities)

        merchant = text_value(entities.get("company"))
        date = text_value(entities.get("date"))
        raw_total = entities.get("total")

        # Handle explicit Malaysian ringgit prefixes.
        # Preserve the original source annotation.
        total_text = text_value(raw_total) or ""

        rm_match = re.fullmatch(
            r"RM\s*(.+)",
            total_text,
            flags=re.IGNORECASE,
        )

        total = decimal_value(
            rm_match.group(1)
            if rm_match
            else raw_total
        )

        if merchant is not None:
            expected["merchant_name"] = merchant

        if date is not None:
            expected["document_date"] = date

        if total is not None:
            expected["grand_total"] = total

        else:
            warnings.append(
                "Review source total annotation"
            )

        # SROIE does not provide a confirmed document-type label.
        provisional_type = "unclassified"

    all_fields = [
        "merchant_name",
        "document_date",
        "invoice_number",
        "receipt_number",
        "currency",
        "grand_total",
        "net_total",
        "tax_total",
        "line_items",
    ]

    return {
        "candidate_id": record["candidate_id"],
        "source_dataset": record["source_dataset"],
        "source_split": record["source_split"],
        "source_record_id": record["source_record_id"],
        "synthetic": record["synthetic"],
        "license": record["license"],
        "image_path": record["image_path"],
        "sha256": actual_hash,
        "width": record["width"],
        "height": record["height"],
        "provisional_type": provisional_type,
        "template": annotations.get("_template_used"),
        "quality": annotations.get("quality"),
        "raw_grand_total": raw_total,
        "expected_fields": expected,
        "unscored_fields": [
            field for field in all_fields
            if field not in expected
        ],
        "warnings": warnings,
        "visual_review": "pending",
        "privacy_review": "pending",
        "ground_truth_review": "pending",
        "selection_status": "pending",
    }


def csv_safe(value):
    """Keep untrusted text from becoming spreadsheet formulas."""

    if value is None:
        return ""

    value = str(value)

    if value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value

    return value


def main():

    source_manifest = json.loads(
        (SOURCE_DIR / "manifest.json").read_text(
            encoding="utf-8"
        )
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    normalized_path = (
        OUTPUT_DIR / "normalized_candidates_v2.json"
    )

    inventory_path = (
        OUTPUT_DIR / "review_inventory_v2.csv"
    )

    if normalized_path.exists() or inventory_path.exists():
        raise FileExistsError(
            "Review outputs already exist. Stopping to preserve them."
        )

    normalized = []
    failures = []

    for record in source_manifest["candidates"]:

        try:
            candidate = normalize_candidate(record)
            normalized.append(candidate)

            print("[PASS]", candidate["candidate_id"])

        except Exception as exc:
            failures.append({
                "candidate_id": record["candidate_id"],
                "error_type": type(exc).__name__,
            })

            print(
                "[FAIL]",
                record["candidate_id"],
                type(exc).__name__,
            )

    hashes = [item["sha256"] for item in normalized]

    duplicates = len(hashes) - len(set(hashes))

    report = {
        "input_candidates": len(source_manifest["candidates"]),
        "normalized_candidates": len(normalized),
        "failures": failures,
        "exact_duplicate_count": duplicates,
        "candidates": normalized,
    }

    normalized_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    columns = [
        "candidate_id",
        "source_dataset",
        "source_split",
        "synthetic",
        "provisional_type",
        "merchant_name",
        "grand_total",
        "template",
        "quality",
        "line_item_count",
        "visual_review",
        "privacy_review",
        "ground_truth_review",
        "selection_status",
        "notes",
    ]

    with inventory_path.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=columns,
        )

        writer.writeheader()

        for item in normalized:

            expected = item["expected_fields"]

            writer.writerow({
                "candidate_id": item["candidate_id"],
                "source_dataset": item["source_dataset"],
                "source_split": item["source_split"],
                "synthetic": item["synthetic"],
                "provisional_type": item["provisional_type"],
                "merchant_name": csv_safe(
                    expected.get("merchant_name")
                ),
                "grand_total": csv_safe(
                    expected.get("grand_total")
                ),
                "template": csv_safe(item["template"]),
                "quality": csv_safe(item["quality"]),
                "line_item_count": len(
                    expected.get("line_items", [])
                ),
                "visual_review": "pending",
                "privacy_review": "pending",
                "ground_truth_review": "pending",
                "selection_status": "pending",
                "notes": "",
            })

    print("\n=== NORMALIZATION SUMMARY ===")

    print("Input candidates:", report["input_candidates"])
    print("Normalized candidates:", len(normalized))
    print("Failures:", len(failures))
    print("Exact duplicates:", duplicates)

    print(
        "Candidates with merchant labels:",
        sum(
            "merchant_name" in x["expected_fields"]
            for x in normalized
        ),
    )

    print(
        "Candidates with normalized totals:",
        sum(
            "grand_total" in x["expected_fields"]
            for x in normalized
        ),
    )

    print(
        "Provisional invoice candidates:",
        sum(
            x["provisional_type"] == "invoice"
            for x in normalized
        ),
    )

    print("Manual review: PENDING")
    print("Outputs:", OUTPUT_DIR)

    return 0 if not failures and duplicates == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
