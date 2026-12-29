"""Local dataset review utility for BillLens AI."""

import hashlib
import json
import os

from datetime import datetime, timezone
from pathlib import Path

import streamlit as st


ROOT = Path(__file__).resolve().parents[1]

REVIEW_DIR = (
    ROOT / "data" / "private" / "stage04_review"
)

MANIFEST = REVIEW_DIR / "normalized_candidates_v2.json"
REVIEW_FILE = REVIEW_DIR / "manual_reviews_v1.json"

IMAGE_DIR = (
    ROOT / "data" / "private"
    / "stage04_candidates" / "images"
).resolve()


st.set_page_config(
    page_title="BillLens AI - Dataset Reviewer",
    page_icon="📄",
    layout="wide",
)

st.title("BillLens AI - Dataset Reviewer")

st.caption(
    "Local review of document images, source annotations "
    "and privacy suitability."
)

manifest_bytes = MANIFEST.read_bytes()

manifest_hash = hashlib.sha256(
    manifest_bytes
).hexdigest()

manifest = json.loads(manifest_bytes)

candidates = {
    item["candidate_id"]: item
    for item in manifest["candidates"]
}

if REVIEW_FILE.exists():

    database = json.loads(
        REVIEW_FILE.read_text(encoding="utf-8")
    )

    if database["manifest_sha256"] != manifest_hash:
        st.error("Dataset manifest has changed.")
        st.stop()

else:

    database = {
        "manifest_sha256": manifest_hash,
        "records": {},
    }

reviews = database["records"]

pending = [
    key for key in candidates
    if key not in reviews
]

total = len(candidates)

safe_count = sum(
    item["privacy"] == "safe_for_model"
    for item in reviews.values()
)

m1, m2, m3, m4 = st.columns(4)

m1.metric("Candidates", total)
m2.metric("Reviewed", len(reviews))
m3.metric("Pending", len(pending))
m4.metric("Privacy cleared", safe_count)

st.progress(len(reviews) / total)

st.sidebar.header("Document navigation")

if "next_candidate" in st.session_state:

    st.session_state["selected_candidate"] = (
        st.session_state.pop("next_candidate")
    )

elif "selected_candidate" not in st.session_state:

    st.session_state["selected_candidate"] = (
        pending[0] if pending
        else next(iter(candidates))
    )

candidate_id = st.sidebar.selectbox(
    "Select candidate",
    options=list(candidates),
    key="selected_candidate",
    format_func=lambda key: (
        f"{'Reviewed' if key in reviews else 'Pending'}"
        f" | {key}"
    ),
)

item = candidates[candidate_id]

old = reviews.get(candidate_id, {})

image_path = (
    ROOT / item["image_path"]
).resolve()

if image_path.parent != IMAGE_DIR:
    st.error("Unexpected image location.")
    st.stop()

image_bytes = image_path.read_bytes()

if hashlib.sha256(image_bytes).hexdigest() != item["sha256"]:
    st.error("Image integrity verification failed.")
    st.stop()

fields = item["expected_fields"]

left, right = st.columns([1, 1])

with left:

    st.subheader("Document image")

    st.image(
        image_bytes,
        width="stretch",
    )

with right:

    st.subheader("Source annotations")

    st.write("Candidate:", candidate_id)
    st.write("Dataset:", item["source_dataset"])
    st.write("Source split:", item["source_split"])
    st.write("Synthetic:", item["synthetic"])
    st.write(
        "Dimensions:",
        f"{item['width']} x {item['height']}",
    )

    st.json(fields, expanded=True)

    st.caption(
        "Source annotations are provisional until "
        "visually verified."
    )


def saved_index(options, key):

    value = old.get(key)

    return (
        options.index(value)
        if value in options
        else None
    )


types = [
    "receipt",
    "invoice",
    "other",
    "uncertain",
]

qualities = [
    "clear",
    "challenging",
    "unreadable",
]

privacy_options = [
    "safe_for_model",
    "needs_redaction",
    "exclude",
    "uncertain",
]

with st.form(f"review_{candidate_id}"):

    st.subheader("Review decision")

    document_type = st.selectbox(
        "Actual document type",
        types,
        index=saved_index(types, "document_type"),
        placeholder="Select document type",
    )

    quality = st.selectbox(
        "Image quality",
        qualities,
        index=saved_index(qualities, "quality"),
        placeholder="Select image quality",
    )

    privacy = st.selectbox(
        "Privacy suitability for model evaluation",
        privacy_options,
        index=saved_index(privacy_options, "privacy"),
        placeholder="Select privacy status",
    )

    verified_fields = st.multiselect(
        "Fields confirmed correct from the image",
        options=list(fields),
        default=old.get("verified_fields", []),
    )

    uncertain_fields = st.multiselect(
        "Fields unclear or unreadable in the image",
        options=list(fields),
        default=old.get("uncertain_fields", []),
    )

    notes = st.text_area(
        "Review notes (optional; do not enter private data)",
        value=old.get("notes", ""),
    )

    submitted = st.form_submit_button(
        "Save review and continue",
        type="primary",
    )

if submitted:

    if not all([document_type, quality, privacy]):

        st.error(
            "Select document type, image quality "
            "and privacy status."
        )
        st.stop()

    if set(verified_fields) & set(uncertain_fields):

        st.error(
            "A field cannot be both verified and uncertain."
        )
        st.stop()

    reviews[candidate_id] = {
        "candidate_id": candidate_id,
        "image_sha256": item["sha256"],
        "document_type": document_type,
        "quality": quality,
        "privacy": privacy,
        "verified_fields": verified_fields,
        "uncertain_fields": uncertain_fields,
        "notes": notes.strip(),
        "reviewed_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }

    temp_file = REVIEW_FILE.with_suffix(".tmp")

    temp_file.write_text(
        json.dumps(
            database,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    os.replace(temp_file, REVIEW_FILE)

    remaining = [
        key for key in candidates
        if key not in reviews
    ]

    if remaining:
        st.session_state["next_candidate"] = remaining[0]

    st.rerun()

if not pending:

    st.success(
        "All dataset candidates have been reviewed. "
        "Benchmark selection is the next stage."
    )

st.sidebar.caption(
    "Reviews are saved locally. "
    "No AI requests are performed by this application."
)
