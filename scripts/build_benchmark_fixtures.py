"""Generate original, privacy-safe BillLens benchmark fixtures."""

import argparse
import hashlib
import json
import os
import tempfile

from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


ROOT = Path(__file__).resolve().parents[1]

PRIVATE = ROOT / "data" / "private"

DRAFT = (
    PRIVATE / "stage04_review" / "benchmark_draft_v1.json"
)

OUTPUT = PRIVATE / "stage04_fixtures"

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 25_000_000


def sha256(path):

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def money(value):

    return str(
        Decimal(value).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )
    )


@lru_cache(maxsize=32)
def font(size, bold=False):

    filename = "arialbd.ttf" if bold else "arial.ttf"

    windows_font = (
        Path(os.environ.get("WINDIR", r"C:\Windows"))
        / "Fonts" / filename
    )

    if windows_font.exists():
        return ImageFont.truetype(
            str(windows_font), size
        )

    fallback = (
        "DejaVuSans-Bold.ttf"
        if bold
        else "DejaVuSans.ttf"
    )

    return ImageFont.truetype(fallback, size)


def render_invoice(spec, destination):

    image = Image.new(
        "RGB",
        (1200, 1600),
        "#FFFFFF",
    )

    draw = ImageDraw.Draw(image)

    accent = spec["color"]
    ink = "#172033"

    def text(x, y, value, size=28,
             bold=False, fill=ink, anchor=None):

        draw.text(
            (x, y),
            str(value),
            font=font(size, bold),
            fill=fill,
            anchor=anchor,
        )

    style = spec["style"]

    if style == "banner":

        draw.rectangle(
            (0, 0, 1200, 180),
            fill=accent,
        )

        text(60, 30, "INVOICE", 52, True, "#FFFFFF")
        text(60, 105, spec["merchant"], 34, True, "#FFFFFF")

    elif style == "sidebar":

        draw.rectangle(
            (0, 0, 24, 1600),
            fill=accent,
        )

        text(70, 55, spec["merchant"], 33, True)
        text(1120, 115, "INVOICE", 50, True, accent, "ra")

    elif style == "boxed":

        draw.rectangle(
            (35, 35, 1165, 175),
            outline=accent,
            width=4,
        )

        text(65, 55, "TAX INVOICE", 44, True, accent)
        text(65, 115, spec["merchant"], 30, True)

    else:

        text(60, 45, "SERVICE INVOICE", 46, True, accent)
        text(60, 115, spec["merchant"], 34, True)

        draw.line(
            (60, 180, 1140, 180),
            fill=accent,
            width=4,
        )

    text(70, 225, "Invoice number", 26, True)

    text(
        70,
        266,
        spec["number"] or "Not provided",
        30,
    )

    text(760, 225, "Invoice date", 26, True)
    text(760, 266, spec["date"], 30)

    text(70, 335, "Currency: " + spec["currency"], 28)

    draw.rectangle(
        (60, 400, 1140, 465),
        fill=accent,
    )

    text(80, 420, "DESCRIPTION", 25, True, "#FFFFFF")
    text(690, 420, "QTY", 25, True, "#FFFFFF", "ra")
    text(900, 420, "UNIT PRICE", 25, True, "#FFFFFF", "ra")
    text(1120, 420, "AMOUNT", 25, True, "#FFFFFF", "ra")

    subtotal = Decimal("0")
    items = []
    y = 490

    for description, quantity, unit_price in spec["rows"]:

        quantity = Decimal(str(quantity))
        price = Decimal(unit_price)

        amount = quantity * price
        subtotal += amount

        items.append({
            "description": description,
            "quantity": str(quantity),
            "unit_price": money(price),
            "amount": money(amount),
        })

        text(80, y, description, 27)
        text(690, y, str(quantity), 27, anchor="ra")
        text(900, y, money(price), 27, anchor="ra")
        text(1120, y, money(amount), 27, anchor="ra")

        draw.line(
            (70, y + 52, 1130, y + 52),
            fill="#DDE2E8",
            width=2,
        )

        y += 74

    tax = Decimal(
        money(
            subtotal * Decimal(spec["tax_rate"]) / 100
        )
    )

    calculated_total = subtotal + tax

    printed_total = Decimal(
        spec.get("printed_total", str(calculated_total))
    )

    summary_y = y + 45

    text(650, summary_y, "Subtotal", 30, True)
    text(
        1120, summary_y, money(subtotal),
        30, True, anchor="ra"
    )

    text(
        650,
        summary_y + 60,
        f"Tax ({spec['tax_rate']}%)",
        30,
    )

    text(
        1120, summary_y + 60, money(tax),
        30, anchor="ra"
    )

    draw.rectangle(
        (620, summary_y + 125, 1140, summary_y + 205),
        fill=accent,
    )

    text(
        640, summary_y + 145,
        "GRAND TOTAL", 28, True, "#FFFFFF"
    )

    text(
        1120,
        summary_y + 145,
        money(printed_total),
        34,
        True,
        "#FFFFFF",
        "ra",
    )

    text(
        70, 1510,
        "Synthetic demonstration document - no real transaction",
        22, False, "#697386"
    )

    image.save(destination, format="PNG")

    expected = {
        "document_type": "invoice",
        "merchant_name": spec["merchant"],
        "document_date": spec["date"],
        "invoice_number": spec["number"],
        "currency": spec["currency"],
        "net_total": money(subtotal),
        "tax_total": money(tax),
        "grand_total": money(printed_total),
        "line_items": items,
    }

    behavior = {
        "total_consistency": (
            "consistent"
            if printed_total == calculated_total
            else "mismatch"
        ),
        "calculated_total": money(calculated_total),
        "missing_fields": (
            ["invoice_number"]
            if spec["number"] is None
            else []
        ),
        "requires_review": (
            printed_total != calculated_total
            or spec["number"] is None
        ),
    }

    return expected, behavior


SPECS = [

    {
        "id": "fixture_F01",
        "merchant": "Northstar Demo Supplies",
        "number": "DEMO-INV-001",
        "date": "2026-12-01",
        "currency": "INR",
        "tax_rate": "18",
        "style": "banner",
        "color": "#174EA6",
        "rows": [
            ("Office stationery kits", 2, "800.00"),
            ("Document folders", 3, "150.00"),
            ("Delivery service", 1, "350.00"),
        ],
        "question": (
            "What is the merchant name, invoice number "
            "and total payable amount?"
        ),
    },

    {
        "id": "fixture_F02",
        "merchant": "Vertex Demo Technology",
        "number": "DEMO-INV-002",
        "date": "2026-12-03",
        "currency": "USD",
        "tax_rate": "7.5",
        "style": "sidebar",
        "color": "#116B53",
        "rows": [
            ("Wireless keyboard", 2, "125.00"),
            ("USB adapters", 4, "17.50"),
            ("Monitor stand", 1, "89.99"),
            ("Network cables", 3, "32.00"),
            ("Cable organizers", 10, "3.50"),
            ("Laptop sleeves", 2, "45.00"),
        ],
        "question": (
            "Extract all line items with quantities, "
            "unit prices and amounts."
        ),
    },

    {
        "id": "fixture_F03",
        "merchant": "Aurora Demo Consulting",
        "number": "DEMO-INV-003",
        "date": "2026-12-05",
        "currency": "EUR",
        "tax_rate": "18",
        "style": "boxed",
        "color": "#9A3412",
        "printed_total": "1790.00",
        "rows": [
            ("Consultation sessions", 3, "250.00"),
            ("Research services", 2, "375.00"),
        ],
        "question": (
            "Is the printed grand total consistent with "
            "the subtotal and tax? Explain any difference."
        ),
    },

    {
        "id": "fixture_F04",
        "merchant": "Clearview Demo Services",
        "number": None,
        "date": "2026-12-07",
        "currency": "GBP",
        "tax_rate": "20",
        "style": "minimal",
        "color": "#6D28D9",
        "rows": [
            ("Equipment servicing", 2, "90.00"),
            ("Inspection service", 1, "45.00"),
        ],
        "question": (
            "What is the invoice number? If it is missing, "
            "state that clearly instead of guessing."
        ),
    },
]


def render_timetable(destination):

    image = Image.new(
        "RGB", (1200, 900), "#F1F5F9"
    )

    draw = ImageDraw.Draw(image)

    draw.rectangle(
        (0, 0, 1200, 160),
        fill="#334155",
    )

    draw.text(
        (55, 48),
        "WEEKLY STUDY PLAN",
        font=font(48, True),
        fill="white",
    )

    schedule = [
        ("Monday", "Python programming"),
        ("Tuesday", "Machine learning"),
        ("Wednesday", "Computer vision"),
        ("Thursday", "Data structures"),
        ("Friday", "Project documentation"),
    ]

    for index, (day, activity) in enumerate(schedule):

        y = 200 + index * 120

        draw.rounded_rectangle(
            (50, y, 1150, y + 95),
            radius=12,
            fill="#FFFFFF",
        )

        draw.text(
            (80, y + 28),
            day,
            font=font(32, True),
            fill="#334155",
        )

        draw.text(
            (410, y + 28),
            activity,
            font=font(32),
            fill="#172033",
        )

    image.save(destination, format="PNG")


def prepare_photo(source, destination):

    if not source.is_file():
        raise FileNotFoundError(source)

    if source.stat().st_size > MAX_BYTES:
        raise ValueError("Photo exceeds 10 MB.")

    with Image.open(source) as image:

        if image.format not in {"JPEG", "PNG", "WEBP"}:
            raise ValueError("Unsupported photo format.")

        if image.width * image.height > MAX_PIXELS:
            raise ValueError("Photo exceeds pixel limit.")

        clean = ImageOps.exif_transpose(image).convert("RGB")

        clean.thumbnail((1600, 1600))

        clean.save(
            destination,
            format="JPEG",
            quality=90,
            optimize=True,
        )


def make_case(
    case_id, filename, staging, expected,
    behavior, question, template, synthetic=True
):

    file = staging / filename

    if file.stat().st_size > MAX_BYTES:
        raise ValueError(f"Fixture exceeds size limit: {case_id}")

    with Image.open(file) as image:
        image.verify()

    return {
        "case_id": case_id,
        "split": "heldout",
        "source_dataset": (
            "BillLens original fixtures"
            if synthetic
            else "User-provided neutral photograph"
        ),
        "source_split": "local_fixture",
        "source_record_id": case_id,
        "synthetic": synthetic,
        "license": (
            "Project-authored synthetic fixture"
            if synthetic
            else "Private evaluation only"
        ),
        "template": template,
        "image_path": (
            OUTPUT / filename
        ).relative_to(ROOT).as_posix(),
        "sha256": sha256(file),
        "quality": "clear",
        "expected_fields": expected,
        "expected_behavior": behavior,
        "user_question": question,
        "audit_notes": [
            "Prepared specifically for local benchmark evaluation."
        ],
    }


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--photo",
        type=Path,
        required=True,
    )

    args = parser.parse_args()

    if OUTPUT.exists():
        raise FileExistsError(
            "Fixture output directory already exists."
        )

    draft = json.loads(
        DRAFT.read_bytes()
    )

    if draft["status"] != "draft":
        raise ValueError("Unexpected benchmark draft status.")

    if len(draft["cases"]) != 24:
        raise ValueError("Expected 24 existing benchmark cases.")

    for item in draft["cases"]:

        if sha256(
            ROOT / item["image_path"]
        ) != item["sha256"]:

            raise ValueError(
                f"Existing image changed: {item['case_id']}"
            )

    with tempfile.TemporaryDirectory(dir=PRIVATE) as temp:

        staging = Path(temp) / "stage04_fixtures"
        staging.mkdir()

        fixtures = []

        for spec in SPECS:

            filename = spec["id"] + ".png"

            expected, behavior = render_invoice(
                spec,
                staging / filename,
            )

            fixtures.append(
                make_case(
                    spec["id"],
                    filename,
                    staging,
                    expected,
                    behavior,
                    spec["question"],
                    spec["style"],
                )
            )

        negative_expected = {
            "document_type": "other",
            "merchant_name": None,
            "document_date": None,
            "grand_total": None,
        }

        negative_behavior = {
            "reject_as_unsupported": True,
            "do_not_infer_transaction_fields": True,
        }

        prepare_photo(
            args.photo,
            staging / "fixture_F05.jpg",
        )

        fixtures.append(
            make_case(
                "fixture_F05",
                "fixture_F05.jpg",
                staging,
                negative_expected,
                negative_behavior,
                "Is this a receipt or invoice?",
                "neutral_photo",
                synthetic=False,
            )
        )

        render_timetable(
            staging / "fixture_F06.png"
        )

        fixtures.append(
            make_case(
                "fixture_F06",
                "fixture_F06.png",
                staging,
                negative_expected,
                negative_behavior,
                "Does this image contain a financial transaction?",
                "study_timetable",
            )
        )

        cases = draft["cases"] + fixtures

        counts = Counter(
            item["split"] for item in cases
        )

        if len(cases) != 30:
            raise ValueError("Expected 30 benchmark cases.")

        if counts != {"development": 10, "heldout": 20}:
            raise ValueError("Unexpected final split counts.")

        if len({x["sha256"] for x in cases}) != 30:
            raise ValueError("Duplicate images detected.")

        if len({x["case_id"] for x in cases}) != 30:
            raise ValueError("Duplicate case IDs detected.")

        report = {
            **draft,
            "status": "pending_visual_check",
            "draft_sha256": sha256(DRAFT),
            "selected_count": 30,
            "remaining_cases_required": 0,
            "split_counts": dict(counts),
            "cases": cases,
        }

        (staging / "benchmark_candidate_v1.json").write_text(
            json.dumps(
                report,
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        staging.rename(OUTPUT)

    print("=== BENCHMARK FIXTURE SUMMARY ===")

    for item in fixtures:
        print(
            "[PASS]",
            item["case_id"],
            "|",
            item["expected_fields"]["document_type"],
        )

    print("\nExisting cases: 24")
    print("New fixtures: 6")
    print("Total cases: 30")
    print("Development: 10")
    print("Held-out: 20")

    print("\nImage integrity: PASS")
    print("Duplicate image check: PASS")
    print("Duplicate case ID check: PASS")

    print("\nVisual fixture review: PENDING")
    print("Output:", OUTPUT)


if __name__ == "__main__":
    main()
