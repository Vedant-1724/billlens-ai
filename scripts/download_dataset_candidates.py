"""Download reproducible document candidates for BillLens AI."""

import hashlib
import json
import random
import time
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from PIL import Image

from src.config import PROJECT_ROOT, get_settings


BASE_URL = "https://datasets-server.huggingface.co"

ROOT = PROJECT_ROOT / "data" / "private" / "stage04_candidates"
IMAGE_DIR = ROOT / "images"
METADATA_DIR = ROOT / "metadata"

SOURCE_SPECS = [
    {
        "dataset": "jsdnrs/ICDAR2019-SROIE",
        "config": "default",
        "split": "train",
        "prefix": "sroie_train",
        "available": 626,
        "count": 12,
        "seed": 42,
        "synthetic": False,
    },
    {
        "dataset": "jsdnrs/ICDAR2019-SROIE",
        "config": "default",
        "split": "test",
        "prefix": "sroie_test",
        "available": 361,
        "count": 12,
        "seed": 43,
        "synthetic": False,
    },
    {
        "dataset": "alamgirqazi/invoice-ocr-synthetic",
        "config": "default",
        "split": "train",
        "prefix": "invoice_synth",
        "available": 2814,
        "count": 20,
        "seed": 44,
        "synthetic": True,
    },
]


def fetch(url, max_bytes):
    """Fetch public dataset resources with bounded retries."""

    for attempt in range(3):
        try:
            request = Request(
                url,
                headers={"User-Agent": "BillLensAI/1.0"},
            )

            with urlopen(request, timeout=60) as response:
                data = response.read(max_bytes + 1)

            if len(data) > max_bytes:
                raise ValueError("Download exceeds size limit.")

            return data

        except HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504}:
                raise

            if attempt == 2:
                raise

        except (URLError, TimeoutError):
            if attempt == 2:
                raise

        time.sleep(2 ** attempt)


def select_indices(total, count, seed):
    """Sample across the dataset rather than adjacent rows."""

    rng = random.Random(seed)

    return [
        rng.randrange(
            i * total // count,
            (i + 1) * total // count,
        )
        for i in range(count)
    ]


def get_row(spec, index):
    params = {
        "dataset": spec["dataset"],
        "config": spec["config"],
        "split": spec["split"],
        "offset": index,
        "length": 1,
    }

    url = BASE_URL + "/rows?" + urlencode(params)

    data = json.loads(
        fetch(url, 4 * 1024 * 1024)
    )

    if data.get("num_rows_total") != spec["available"]:
        raise RuntimeError(
            "Dataset row count changed since source verification."
        )

    entry = data["rows"][0]

    if entry["row_idx"] != index:
        raise RuntimeError("Unexpected dataset row index.")

    return entry["row"]


def get_annotations(spec, row):
    if not spec["synthetic"]:
        return {
            "entities": row["entities"],
        }

    fields = [
        "supplier_name",
        "supplier_address",
        "document_number",
        "invoice_number",
        "receipt_number",
        "document_date",
        "document_currency",
        "document_total_amount",
        "document_total_net",
        "document_total_tax",
        "document_category",
        "_template_used",
        "quality",
        "line_items",
        "taxes",
    ]

    return {
        field: row.get(field)
        for field in fields
    }


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def download_candidate(spec, index, settings):

    candidate_id = f"{spec['prefix']}_{index:04d}"

    metadata_path = METADATA_DIR / (
        candidate_id + ".json"
    )

    # Resume safely without downloading completed files again.
    if metadata_path.exists():

        record = json.loads(
            metadata_path.read_text(encoding="utf-8")
        )

        existing_image = PROJECT_ROOT / record["image_path"]

        if existing_image.parent.resolve() != IMAGE_DIR.resolve():
            raise RuntimeError("Unexpected stored image path.")

        if not existing_image.is_file():
            raise RuntimeError("Stored image is missing.")

        if sha256(existing_image.read_bytes()) != record["sha256"]:
            raise RuntimeError("Stored image hash mismatch.")

        print("[SKIP - VERIFIED]", candidate_id)
        return record

    row = get_row(spec, index)

    image_url = row["image"]["src"]

    if urlparse(image_url).scheme != "https":
        raise RuntimeError("Expected HTTPS image reference.")

    image_bytes = fetch(
        image_url,
        settings.max_image_size_bytes,
    )

    with Image.open(BytesIO(image_bytes)) as image:

        image_format = image.format
        width, height = image.size

        if width * height > settings.max_image_pixels:
            raise ValueError("Image exceeds pixel limit.")

        image.verify()

    extensions = {
        "JPEG": ".jpg",
        "PNG": ".png",
        "WEBP": ".webp",
    }

    extension = extensions.get(image_format)

    if not extension:
        raise ValueError("Unsupported image format.")

    image_path = IMAGE_DIR / (
        candidate_id + extension
    )

    image_hash = sha256(image_bytes)

    if image_path.exists():
        if sha256(image_path.read_bytes()) != image_hash:
            raise RuntimeError(
                "Existing candidate differs from downloaded image."
            )
    else:
        image_path.write_bytes(image_bytes)

    record = {
        "candidate_id": candidate_id,
        "source_dataset": spec["dataset"],
        "source_config": spec["config"],
        "source_split": spec["split"],
        "source_row_index": index,
        "source_record_id": (
            row.get("file_name")
            if spec["synthetic"]
            else row.get("key")
        ),
        "synthetic": spec["synthetic"],
        "license": "CC-BY-4.0",
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
        "image_path": image_path.relative_to(
            PROJECT_ROOT
        ).as_posix(),
        "image_format": image_format,
        "width": width,
        "height": height,
        "sha256": image_hash,
        "source_annotations": get_annotations(spec, row),
        "review_status": "pending",
    }

    metadata_path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(
        "[DOWNLOADED]",
        candidate_id,
        f"({width} x {height})",
    )

    return record


def main():

    settings = get_settings()

    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    METADATA_DIR.mkdir(parents=True, exist_ok=True)

    records = []
    failures = []

    for spec in SOURCE_SPECS:

        print("\n" + "=" * 65)
        print("SOURCE:", spec["dataset"])
        print("SPLIT:", spec["split"])
        print("=" * 65)

        indices = select_indices(
            spec["available"],
            spec["count"],
            spec["seed"],
        )

        for index in indices:

            try:
                record = download_candidate(
                    spec,
                    index,
                    settings,
                )

                records.append(record)

            except Exception as exc:

                candidate_id = f"{spec['prefix']}_{index:04d}"

                failures.append({
                    "candidate_id": candidate_id,
                    "error_type": type(exc).__name__,
                    "error_code": getattr(exc, "code", None),
                })

                print(
                    "[FAIL]",
                    candidate_id,
                    type(exc).__name__,
                    getattr(exc, "code", ""),
                )

    hashes = [record["sha256"] for record in records]

    duplicate_count = len(hashes) - len(set(hashes))

    manifest = {
        "planned_candidates": 44,
        "completed_candidates": len(records),
        "failed_candidates": failures,
        "exact_duplicate_count": duplicate_count,
        "source_specs": SOURCE_SPECS,
        "candidates": records,
    }

    manifest_path = ROOT / "manifest.json"

    manifest_path.write_text(
        json.dumps(
            manifest,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n=== DATASET DOWNLOAD SUMMARY ===")
    print("Planned candidates: 44")
    print("Completed candidates:", len(records))
    print("Failed candidates:", len(failures))
    print("Exact duplicate images:", duplicate_count)

    print(
        "Real document candidates:",
        sum(not r["synthetic"] for r in records),
    )

    print(
        "Synthetic document candidates:",
        sum(r["synthetic"] for r in records),
    )

    print("Manifest:", manifest_path)

    passed = (
        len(records) == 44
        and not failures
        and duplicate_count == 0
    )

    print(
        "Stage 4B acquisition:",
        "PASS" if passed else "REVIEW REQUIRED",
    )

    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
