"""Prepare an audited benchmark draft for BillLens AI."""

import hashlib
import json
import re

from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

REVIEW_DIR = ROOT / "data" / "private" / "stage04_review"

MANIFEST = REVIEW_DIR / "normalized_candidates_v2.json"
REVIEWS = REVIEW_DIR / "manual_reviews_v1.json"
OUTPUT = REVIEW_DIR / "benchmark_draft_v1.json"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def merchant_key(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())


def main():

    manifest_bytes = MANIFEST.read_bytes()
    review_bytes = REVIEWS.read_bytes()

    candidates = json.loads(
        manifest_bytes
    )["candidates"]

    review_data = json.loads(review_bytes)
    reviews = review_data["records"]

    if review_data["manifest_sha256"] != sha256(manifest_bytes):
        raise ValueError("Review manifest mismatch.")

    candidate_ids = {
        item["candidate_id"] for item in candidates
    }

    if candidate_ids != set(reviews):
        raise ValueError("Incomplete or inconsistent review records.")

    quarantine = {
        "invoice_synth_0104",
        "invoice_synth_0273",
        "invoice_synth_0607",
        "invoice_synth_1132",
    }

    test_merchants = {
        merchant_key(item["expected_fields"]["merchant_name"])
        for item in candidates
        if not item["synthetic"]
        and item["source_split"] == "test"
    }

    development_templates = {
        "formal_corporate",
        "utility_bill",
    }

    core_fields = {
        "merchant_name",
        "document_date",
        "grand_total",
    }

    line_item_fields = [
        "description",
        "quantity",
        "unit_price",
        "amount",
    ]

    selected = []
    excluded = []

    for item in candidates:

        candidate_id = item["candidate_id"]
        review = reviews[candidate_id]

        image_path = ROOT / item["image_path"]

        if sha256(image_path.read_bytes()) != item["sha256"]:
            raise ValueError(
                f"Image integrity mismatch: {candidate_id}"
            )

        if review["image_sha256"] != item["sha256"]:
            raise ValueError(
                f"Review image mismatch: {candidate_id}"
            )

        reason = None

        if candidate_id in quarantine:
            reason = "Payment-details privacy quarantine"

        elif review["privacy"] != "safe_for_model":
            reason = "Privacy review not cleared"

        elif (
            not item["synthetic"]
            and item["source_split"] == "train"
            and merchant_key(
                item["expected_fields"]["merchant_name"]
            ) in test_merchants
        ):
            reason = "Cross-split merchant overlap"

        if reason:

            excluded.append({
                "candidate_id": candidate_id,
                "reason": reason,
            })

            continue

        verified = set(review["verified_fields"])
        document_type = review["document_type"]
        quality = review["quality"]

        audit_notes = []

        if candidate_id == "sroie_train_0040":

            verified.add("grand_total")

            audit_notes.append(
                "Grand total visually confirmed during secondary audit."
            )

        if candidate_id == "invoice_synth_0419":

            document_type = "invoice"

            verified.discard("currency")

            audit_notes.append(
                "Invoice classification corrected from visible heading."
            )

        if item["quality"] == "faded":

            quality = "challenging"

            audit_notes.append(
                "Visible fading and scan artifacts."
            )

        expected = {
            field: value
            for field, value in item["expected_fields"].items()
            if field in verified
        }

        if not core_fields.issubset(expected):

            excluded.append({
                "candidate_id": candidate_id,
                "reason": "Core ground truth not verified",
            })

            continue

        expected["document_type"] = document_type

        if "line_items" in expected:

            if candidate_id == "invoice_synth_0901":

                expected.pop("line_items")

                audit_notes.append(
                    "Some printed item descriptions are truncated."
                )

            else:

                expected["line_items"] = [
                    {
                        key: row[key]
                        for key in line_item_fields
                        if key in row
                    }
                    for row in expected["line_items"]
                ]

        if not item["synthetic"]:

            split = (
                "development"
                if item["source_split"] == "train"
                else "heldout"
            )

        else:

            split = (
                "development"
                if item["template"] in development_templates
                else "heldout"
            )

        selected.append({
            "case_id": candidate_id,
            "split": split,
            "source_dataset": item["source_dataset"],
            "source_split": item["source_split"],
            "source_record_id": item["source_record_id"],
            "synthetic": item["synthetic"],
            "license": item["license"],
            "template": item["template"],
            "image_path": item["image_path"],
            "sha256": item["sha256"],
            "quality": quality,
            "expected_fields": expected,
            "audit_notes": audit_notes,
        })

    counts = Counter(
        item["split"] for item in selected
    )

    if len(selected) != 24:
        raise ValueError(
            f"Expected 24 selected candidates, got {len(selected)}."
        )

    if counts != {"development": 10, "heldout": 14}:
        raise ValueError(
            f"Unexpected benchmark split: {counts}"
        )

    dev_merchants = {
        merchant_key(x["expected_fields"]["merchant_name"])
        for x in selected
        if x["split"] == "development"
    }

    test_merchants = {
        merchant_key(x["expected_fields"]["merchant_name"])
        for x in selected
        if x["split"] == "heldout"
    }

    if dev_merchants & test_merchants:
        raise ValueError("Merchant leakage detected.")

    hashes = [x["sha256"] for x in selected]

    if len(hashes) != len(set(hashes)):
        raise ValueError("Duplicate image hashes detected.")

    report = {
        "benchmark_id": "billlens-benchmark-v1",
        "status": "draft",
        "target_size": 30,
        "manifest_sha256": sha256(manifest_bytes),
        "reviews_sha256": sha256(review_bytes),
        "selected_count": len(selected),
        "excluded_count": len(excluded),
        "remaining_cases_required": 6,
        "split_counts": dict(counts),
        "cases": selected,
        "excluded": excluded,
    }

    with OUTPUT.open("x", encoding="utf-8") as file:

        json.dump(
            report,
            file,
            indent=2,
            ensure_ascii=False,
        )

    print("=== BENCHMARK DRAFT SUMMARY ===")

    print("Reviewed candidates:", len(candidates))
    print("Selected candidates:", len(selected))
    print("Excluded candidates:", len(excluded))

    print("\nDevelopment set:", counts["development"])
    print("Held-out set:", counts["heldout"])

    print("\nDocument types:")

    for key, value in Counter(
        x["expected_fields"]["document_type"]
        for x in selected
    ).items():
        print(f"  {key}: {value}")

    print("\nExclusions:")

    for item in excluded:
        print(
            item["candidate_id"],
            "|",
            item["reason"],
        )

    print("\nImage integrity: PASS")
    print("Exact duplicate check: PASS")
    print("Merchant overlap check: PASS")
    print("Additional cases required: 6")
    print("Benchmark draft: PASS")
    print("Output:", OUTPUT)


if __name__ == "__main__":
    main()
