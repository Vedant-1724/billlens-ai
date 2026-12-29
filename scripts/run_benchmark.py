"""Resumable evaluation of the frozen BillLens benchmark."""

import argparse
import hashlib
import json
import re

from collections import Counter, defaultdict
from pathlib import Path
from time import sleep

from evaluation.scoring import (
    SCORING_VERSION,
    score_case,
    failed_case_score,
)

from src.config import get_settings
from src.extraction import (
    ExtractionError,
    extract_document,
)

from src.image_processing import prepare_image_file

from src.prompts import (
    BASE_PROMPT,
    PROMPT_VERSION,
    build_prompt,
)

from src.schemas import (
    DocumentExtraction,
    get_response_format,
)


ROOT = Path(__file__).resolve().parents[1]

PRIVATE = ROOT / "data" / "private"

BENCHMARK = (
    PRIVATE / "stage04_review"
    / "benchmark_frozen_v1.json"
)

REUSABLE_REPORT = (
    PRIVATE / "stage07_live"
    / "live_extraction_20261228T144545_926877Z.json"
)


def digest(data):

    return hashlib.sha256(data).hexdigest()


def json_hash(value):

    return digest(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    )


def question_for(case):

    if case.get("user_question"):

        return case["user_question"]

    if case["expected_fields"]["document_type"] == "invoice":

        return (
            "What are the merchant name, invoice number, "
            "currency and final payable amount?"
        )

    return (
        "What is the merchant name and total payable "
        "amount? State the currency if it is unambiguous."
    )


def reusable_response(
    case,
    image,
    question,
    settings,
    schema_hash,
):

    if not REUSABLE_REPORT.exists():

        return None

    report = json.loads(
        REUSABLE_REPORT.read_bytes()
    )

    if report.get("case_id") != case["case_id"]:

        return None

    if report.get("status") != "schema_valid":

        return None

    if report.get("question") != question:

        return None

    metadata = report["metadata"]

    checks = {
        "model": settings.gemini_model,
        "prompt_version": PROMPT_VERSION,
        "prompt_sha256": digest(
            build_prompt(question).encode("utf-8")
        ),
        "schema_sha256": schema_hash,
        "source_sha256": image.source_sha256,
        "processed_sha256": image.processed_sha256,
    }

    if any(
        metadata.get(key) != expected
        for key, expected in checks.items()
    ):

        return None

    return {
        "extraction": report["extraction"],
        "metadata": metadata,
    }


def summarize(cases, records):

    attempted = len(records)

    valid = [
        item for item in records
        if item["status"] == "schema_valid"
    ]

    field_correct = sum(
        item["score"]["field_correct"]
        for item in records
    )

    field_total = sum(
        item["score"]["field_total"]
        for item in records
    )

    behavior_correct = sum(
        item["score"]["behavior_correct"]
        for item in records
    )

    behavior_total = sum(
        item["score"]["behavior_total"]
        for item in records
    )

    case_passes = sum(
        item["score"]["case_pass"]
        for item in records
    )

    per_field = defaultdict(
        lambda: {"correct": 0, "total": 0}
    )

    for record in records:

        for field, passed in (
            record["score"]["field_results"].items()
        ):

            per_field[field]["total"] += 1
            per_field[field]["correct"] += int(passed)

    for item in per_field.values():

        item["accuracy_pct"] = round(
            100 * item["correct"] / item["total"],
            2,
        )

    return {
        "planned_cases": len(cases),
        "attempted_cases": attempted,
        "not_run": len(cases) - attempted,
        "schema_valid_cases": len(valid),
        "extraction_failures": attempted - len(valid),
        "case_passes": case_passes,
        "case_pass_rate_attempted_pct": (
            round(100 * case_passes / attempted, 2)
            if attempted else None
        ),
        "field_correct": field_correct,
        "field_total": field_total,
        "field_accuracy_pct": (
            round(100 * field_correct / field_total, 2)
            if field_total else None
        ),
        "behavior_correct": behavior_correct,
        "behavior_total": behavior_total,
        "behavior_accuracy_pct": (
            round(
                100 * behavior_correct / behavior_total,
                2,
            )
            if behavior_total else None
        ),
        "reused_responses": sum(
            item["origin"] == "stage07_reuse"
            for item in records
        ),
        "new_api_attempts": sum(
            item["new_api_attempts"]
            for item in records
        ),
        "answer_review_pending": len(valid),
        "validation_statuses": dict(Counter(
            item["score"]["validation"]["status"]
            for item in valid
        )),
        "per_field": dict(per_field),
        "final": attempted == len(cases),
    }


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--split",
        choices=["development", "heldout"],
        required=True,
    )

    parser.add_argument(
        "--run-id",
        required=True,
    )

    parser.add_argument(
        "--max-new-cases",
        type=int,
    )

    parser.add_argument(
        "--approve-heldout",
        action="store_true",
    )

    args = parser.parse_args()

    if not re.fullmatch(
        r"[A-Za-z0-9_-]{1,60}",
        args.run_id,
    ):

        raise ValueError("Invalid run identifier.")

    if (
        args.max_new_cases is not None
        and args.max_new_cases < 1
    ):

        raise ValueError("Invalid case limit.")

    if args.split == "heldout" and not args.approve_heldout:

        raise ValueError(
            "Held-out evaluation requires explicit approval."
        )

    benchmark_bytes = BENCHMARK.read_bytes()

    benchmark = json.loads(benchmark_bytes)

    if benchmark["status"] != "frozen":

        raise ValueError("Benchmark is not frozen.")

    cases = [
        case for case in benchmark["cases"]
        if case["split"] == args.split
    ]

    cases.sort(
        key=lambda case: (
            case["case_id"] != "invoice_synth_0451",
            case["case_id"],
        )
    )

    settings = get_settings().model_copy(
        update={"gemini_max_retries": 0}
    )

    schema_hash = json_hash(
        get_response_format()["schema"]
    )

    run_metadata = {
        "run_id": args.run_id,
        "split": args.split,
        "benchmark_sha256": digest(benchmark_bytes),
        "model": settings.gemini_model,
        "prompt_version": PROMPT_VERSION,
        "prompt_base_sha256": digest(
            BASE_PROMPT.encode("utf-8")
        ),
        "schema_sha256": schema_hash,
        "scoring_version": SCORING_VERSION,
        "timeout_seconds": settings.gemini_timeout_seconds,
        "max_retries": 0,
        "max_image_size_mb": settings.max_image_size_mb,
        "max_image_pixels": settings.max_image_pixels,
        "code_hashes": {
            name: digest((ROOT / name).read_bytes())
            for name in [
                "evaluation/scoring.py",
                "src/extraction.py",
                "src/validation.py",
                "src/image_processing.py",
                "src/prompts.py",
                "src/schemas.py",
                "scripts/run_benchmark.py",
            ]
        },
    }

    fingerprint = json_hash(run_metadata)

    directory = (
        PRIVATE / "stage09_evaluation"
        / args.run_id / args.split
    )

    results_dir = directory / "results"

    results_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    meta_path = directory / "run_metadata.json"

    if meta_path.exists():

        previous = json.loads(
            meta_path.read_bytes()
        )

        if previous != run_metadata:

            raise ValueError(
                "Run configuration changed. "
                "Use a new run ID."
            )

    else:

        with meta_path.open("x", encoding="utf-8") as file:

            json.dump(
                run_metadata,
                file,
                indent=2,
            )

    records = []
    backlog = []

    for case in cases:

        case_id = case["case_id"]

        if not re.fullmatch(
            r"[A-Za-z0-9_-]+",
            case_id,
        ):

            raise ValueError("Invalid benchmark case ID.")

        path = results_dir / f"{case_id}.json"

        if path.exists():

            report = json.loads(
                path.read_bytes()
            )

            if (
                report["run_fingerprint"] != fingerprint
                or report["case_id"] != case_id
            ):

                raise ValueError("Saved result mismatch.")

            records.append(report)

        else:

            backlog.append(case)

    new_count = 0
    consecutive_failures = 0

    print("=== BILLENS BENCHMARK RUN ===")
    print("Model:", settings.gemini_model)
    print("Split:", args.split)
    print("Planned cases:", len(cases))
    print("Already recorded:", len(records))
    print("Pending cases:", len(backlog))

    for case in backlog:

        if (
            args.max_new_cases is not None
            and new_count >= args.max_new_cases
        ):

            break

        case_id = case["case_id"]

        question = question_for(case)

        image = prepare_image_file(
            ROOT / case["image_path"],
            settings,
        )

        if image.source_sha256 != case["sha256"]:

            raise ValueError(
                f"Frozen image changed: {case_id}"
            )

        print(
            "\nProcessing:",
            case_id,
            flush=True,
        )

        report = {
            "case_id": case_id,
            "run_fingerprint": fingerprint,
            "question": question,
            "origin": "live",
        }

        pause = False

        try:

            reuse = None

            if args.split == "development":

                reuse = reusable_response(
                    case,
                    image,
                    question,
                    settings,
                    schema_hash,
                )

            if reuse is not None:

                report["origin"] = "stage07_reuse"
                report["new_api_attempts"] = 0

                result = DocumentExtraction.model_validate(
                    reuse["extraction"]
                )

                report.update(reuse)

            else:

                run = extract_document(
                    image,
                    question,
                    settings,
                )

                result = run.extraction

                report.update(
                    run.to_dict()
                )

                report["new_api_attempts"] = (
                    run.metadata["attempts"]
                )

            report["status"] = "schema_valid"

            report["score"] = score_case(
                case,
                result,
            )

            consecutive_failures = 0

            print(
                "Field score:",
                report["score"]["field_correct"],
                "/",
                report["score"]["field_total"],
                "|",
                "PASS"
                if report["score"]["case_pass"]
                else "REVIEW",
            )

        except ExtractionError as exc:

            report["status"] = "extraction_failed"

            report["error"] = exc.to_dict()

            report["new_api_attempts"] = exc.attempts

            report["score"] = failed_case_score(case)

            consecutive_failures += 1

            print(
                "Extraction failed:",
                exc.code,
            )

            pause = (
                exc.code in {
                    "RATE_LIMIT",
                    "AUTHORIZATION_ERROR",
                    "CONFIGURATION_ERROR",
                    "INVALID_REQUEST",
                    "MODEL_NOT_FOUND",
                }
                or consecutive_failures >= 2
            )

        path = results_dir / f"{case_id}.json"

        with path.open("x", encoding="utf-8") as file:

            json.dump(
                report,
                file,
                indent=2,
                ensure_ascii=False,
            )

        records.append(report)

        new_count += 1

        summary = summarize(cases, records)

        temporary = directory / "summary.tmp"

        temporary.write_text(
            json.dumps(
                summary,
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        temporary.replace(
            directory / "summary.json"
        )

        if pause:

            print(
                "Run paused safely. "
                "Existing results have been preserved."
            )

            break

        if report["new_api_attempts"]:

            sleep(2)

    summary = summarize(cases, records)

    print("\n=== BENCHMARK SUMMARY ===")

    for key, value in summary.items():

        if key != "per_field":

            print(f"{key}: {value}")

    print("\nPer-field accuracy:")

    for field, item in summary["per_field"].items():

        print(
            field,
            "|",
            f"{item['correct']}/{item['total']}",
            "|",
            f"{item['accuracy_pct']}%",
        )

    print("\nResults:", directory)


if __name__ == "__main__":
    main()
