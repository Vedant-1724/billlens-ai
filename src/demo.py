"""Load verified, publicly distributed demonstration examples."""

import hashlib
import json
from pathlib import Path

from src.config import Settings
from src.image_processing import prepare_image_file
from src.schemas import DocumentExtraction


ROOT = Path(__file__).resolve().parents[1]


def sha256(data: bytes) -> str:

    return hashlib.sha256(data).hexdigest()


def load_demo_catalog(root: Path = ROOT):

    path = root / "data/samples/demo_manifest.json"

    manifest = json.loads(path.read_bytes())

    cases = manifest["cases"]

    if not isinstance(cases, list) or not cases:
        raise ValueError("No demonstration examples available.")

    catalog = {
        case["label"]: case
        for case in cases
    }

    if len(catalog) != len(cases):
        raise ValueError("Duplicate demonstration labels.")

    return catalog


def public_file(
    root: Path,
    relative_path: str,
    allowed_directory: str,
):

    root = root.resolve()

    directory = (
        root / allowed_directory
    ).resolve()

    path = (
        root / relative_path
    ).resolve()

    if (
        not directory.is_relative_to(root)
        or not path.is_relative_to(directory)
    ):
        raise ValueError("Invalid demonstration file path.")

    return path


def load_saved_example(
    case: dict,
    settings: Settings,
    root: Path = ROOT,
):

    if case["synthetic"] is not True:
        raise ValueError("Demonstration must be synthetic.")

    image_path = public_file(
        root,
        case["image_path"],
        "data/samples",
    )

    response_path = public_file(
        root,
        case["response_path"],
        "artifacts/sample_outputs",
    )

    image_data = image_path.read_bytes()
    response_data = response_path.read_bytes()

    if sha256(image_data) != case["sha256"]:
        raise ValueError("Demonstration image integrity failed.")

    if sha256(response_data) != case["response_sha256"]:
        raise ValueError("Demonstration response integrity failed.")

    record = json.loads(response_data)

    metadata = record["metadata"]

    if (
        record["case_id"] != case["case_id"]
        or record["status"] != "schema_valid"
        or metadata["schema_validation"] != "passed"
        or metadata["source_sha256"] != case["sha256"]
    ):
        raise ValueError("Demonstration response mismatch.")

    image = prepare_image_file(
        image_path,
        settings,
    )

    if image.source_sha256 != case["sha256"]:
        raise ValueError("Demonstration source changed.")

    document = DocumentExtraction.model_validate(
        record["extraction"]
    )

    return (
        image,
        document,
        metadata,
        record["question"],
    )
