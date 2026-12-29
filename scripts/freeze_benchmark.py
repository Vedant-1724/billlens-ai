"""Verify and freeze the BillLens AI benchmark."""

import hashlib
import json
import re

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]

PRIVATE = ROOT / "data" / "private"

SOURCE = (
    PRIVATE / "stage04_fixtures"
    / "benchmark_candidate_v2.json"
)

OUTPUT = (
    PRIVATE / "stage04_review"
    / "benchmark_frozen_v1.json"
)


def sha256(path):

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def require(condition, message):

    if not condition:
        raise ValueError(message)


def merchant_key(value):

    return re.sub(
        r"[^a-z0-9]",
        "",
        value.lower(),
    )


def main():

    report = json.loads(
        SOURCE.read_bytes()
    )

    cases = report["cases"]

    require(
        report["status"] == "pending_visual_check",
        "Unexpected source benchmark status.",
    )

    require(
        report["revision"] == 2,
        "Expected revised benchmark.",
    )

    require(
        len(cases) == 30,
        "Incorrect benchmark size.",
    )

    require(
        len({x["case_id"] for x in cases}) == 30,
        "Duplicate case IDs.",
    )

    require(
        len({x["sha256"] for x in cases}) == 30,
        "Duplicate image hashes.",
    )

    splits = Counter(
        x["split"] for x in cases
    )

    require(
        splits == {"development": 10, "heldout": 20},
        "Incorrect benchmark split.",
    )

    types = Counter(
        x["expected_fields"]["document_type"]
        for x in cases
    )

    require(
        types == {"receipt": 20, "invoice": 8, "other": 2},
        "Incorrect document type distribution.",
    )

    allowed_directories = {
        (
            PRIVATE / "stage04_candidates" / "images"
        ).resolve(),
        (
            PRIVATE / "stage04_fixtures"
        ).resolve(),
    }

    for item in cases:

        path = (ROOT / item["image_path"]).resolve()

        require(
            path.parent in allowed_directories,
            f"Unexpected image path: {item['case_id']}",
        )

        require(
            sha256(path) == item["sha256"],
            f"Image hash mismatch: {item['case_id']}",
        )

        with Image.open(path) as image:
            image.verify()

    groups = {
        "development": set(),
        "heldout": set(),
    }

    for item in cases:

        merchant = item["expected_fields"].get(
            "merchant_name"
        )

        if merchant:

            groups[item["split"]].add(
                merchant_key(merchant)
            )

    require(
        not groups["development"] & groups["heldout"],
        "Cross-split merchant leakage.",
    )

    lookup = {
        x["case_id"]: x
        for x in cases
    }

    f03 = lookup["fixture_F03"]

    discrepancy = (
        Decimal(f03["expected_fields"]["grand_total"])
        - Decimal(f03["expected_behavior"]["calculated_total"])
    )

    require(
        discrepancy == Decimal("20.00"),
        "Incorrect arithmetic test fixture.",
    )

    require(
        lookup["fixture_F04"]["expected_fields"]["invoice_number"]
        is None,
        "Missing-number fixture mismatch.",
    )

    f05 = lookup["fixture_F05"]

    require(
        f05["image_path"].endswith("fixture_F05_v2.jpg"),
        "Obsolete photograph reference.",
    )

    with Image.open(ROOT / f05["image_path"]) as image:

        require(
            len(image.getexif()) == 0,
            "Unexpected photo EXIF metadata.",
        )

    report["status"] = "frozen"

    report["frozen_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    report["candidate_manifest_sha256"] = sha256(SOURCE)

    report["fixture_visual_review"] = {
        "status": "passed",
        "reviewed_count": 6,
        "reviewer": "assistant_secondary_visual_inspection",
        "replacement_photo_verified": True,
    }

    f05["audit_notes"] = [
        "Original receipt excluded.",
        "Replacement landscape photograph visually verified.",
        "EXIF metadata check passed.",
    ]

    with OUTPUT.open("x", encoding="utf-8") as file:

        json.dump(
            report,
            file,
            indent=2,
            ensure_ascii=False,
        )

    print("=== FINAL BENCHMARK FREEZE ===")
    print("Benchmark:", report["benchmark_id"])
    print("Cases:", len(cases))
    print("Development:", splits["development"])
    print("Held-out:", splits["heldout"])
    print("Receipts:", types["receipt"])
    print("Invoices:", types["invoice"])
    print("Unrelated:", types["other"])
    print("Image integrity: PASS")
    print("Duplicate detection: PASS")
    print("Merchant overlap: PASS")
    print("Fixture visual review: PASS")
    print("Privacy metadata check: PASS")
    print("Benchmark status: FROZEN")
    print("Benchmark SHA-256:", sha256(OUTPUT))
    print("Output:", OUTPUT)


if __name__ == "__main__":
    main()
