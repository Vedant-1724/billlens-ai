# BillLens AI

**Multimodal Receipt and Invoice Intelligence System**

BillLens AI combines image understanding, natural-language
question answering, structured data extraction, and
deterministic financial validation using Google Gemini.

It transforms receipt and invoice images into structured,
reviewable information rather than simply describing the image.

## Project Overview

Manually entering receipt and invoice information is
time-consuming and susceptible to transcription errors.

BillLens AI automates document interpretation while
highlighting missing, ambiguous, or financially inconsistent
information that requires human intervention.

### Key Features

- JPEG, PNG, and WebP image uploads.
- Natural-language questions about financial documents.
- Receipt, invoice, and unsupported-document classification.
- Structured merchant, date, currency, and document-number extraction.
- Item descriptions, quantities, prices, and totals.
- Independent arithmetic verification using decimal precision.
- Missing-field and uncertainty reporting.
- Human-review warnings for ambiguous or inconsistent results.
- Downloadable JSON analysis reports.
- Offline demonstrations using actual saved Gemini responses.
- API error handling, bounded retries, and timeout protection.
- User authorization before sending uploaded documents to Gemini.

## System Architecture

```mermaid
flowchart TD
    A["Receipt or invoice image"] --> C["Streamlit interface"]
    B["User question"] --> C
    C --> D["Image processing and validation"]
    D --> E["Gemini multimodal inference"]
    E --> F["Pydantic structured response"]
    F --> G["Deterministic financial validation"]
    G --> H["Financial dashboard"]
    G --> I["Uncertainty and review warnings"]
    F --> J["Question and answer"]
    H --> K["JSON report"]
    I --> K
    J --> K
```

The language model performs visual interpretation and
information extraction. A separate Python validation layer
checks available numerical relationships.

Printed totals are preserved even when they disagree with
calculated totals.

## Technology Stack

| Component | Technology |
|---|---|
| Programming language | Python 3.11 |
| Multimodal model | Gemini Helium (`gemini-helium`) |
| AI integration | Google Gen AI SDK |
| Web interface | Streamlit |
| Response schemas | Pydantic |
| Image processing | Pillow |
| Tabular presentation | Pandas |
| Financial calculations | Python Decimal |
| Configuration | python-dotenv |
| Testing | Pytest and Streamlit AppTest |
| Version control | Git |

The model identifier was verified through the project's
Gemini account and successful live multimodal requests.
Model availability can vary by account and provider.

## Installation

Run these commands from the repository directory.

### 1. Create a virtual environment

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

For the verified Windows development environment:

```powershell
python -m pip install -r requirements-lock.txt
python -m pip check
```

Alternatively, install the declared development dependencies:

```powershell
python -m pip install -r requirements-dev.txt
```

### 3. Configure Gemini

Create a local environment file:

```powershell
Copy-Item .env.example .env
```

Add your own Gemini API key to `.env`:

```dotenv
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-helium
GEMINI_TIMEOUT_SECONDS=90
GEMINI_MAX_RETRIES=1
MAX_IMAGE_SIZE_MB=10
MAX_IMAGE_PIXELS=25000000
```

Obtain a key from [Google AI Studio](https://aistudio.google.com/apikey).

Never commit the `.env` file or expose an API key.

### 4. Launch the application

```powershell
python -m streamlit run app.py --server.address 127.0.0.1
```

Open the local URL displayed by Streamlit.

## Application Modes

### Live document analysis

1. Select **Analyze an upload**.
2. Upload a supported image.
3. Enter a document-specific question.
4. Authorize transmission to Google Gemini.
5. Select **Analyze document**.
6. Review the extracted fields, line items, validation results,
   supporting evidence, and answer.
7. Download the structured JSON report if required.

### Saved demonstrations

Select **Saved example** from the sidebar.

Six bundled examples contain actual previously generated
Gemini responses. This mode does not make an API request
and works without an API key.

## Actual Model Demonstrations

The following images and answers are taken from saved
multimodal inference results, not manually fabricated AI
responses.

All publicly distributed financial documents are synthetic.


### Example 1: Consulting invoice (EUR)

<img src="data/samples/invoice_synth_0451.jpg" alt="Consulting invoice (EUR)" width="440">

**Question:** What are the merchant name, invoice number, currency and final payable amount?

**Actual Gemini response:**

> The merchant name is Stellar Consulting Group, the invoice number is INV/2023/00987, the currency is EUR, and the final payable amount is 5343.00.

| Result | Value |
|---|---|
| Model | `gemini-helium` |
| Document type | `invoice` |
| Answer status | `answered` |
| Validation status | `checks_passed` |

[Original image](data/samples/invoice_synth_0451.jpg) |
[Complete JSON response](artifacts/sample_outputs/invoice_synth_0451.json)


### Example 2: Technology invoice (GBP)

<img src="data/samples/invoice_synth_0800.jpg" alt="Technology invoice (GBP)" width="440">

**Question:** What are the merchant name, invoice number, currency and final payable amount?

**Actual Gemini response:**

> The merchant name is Tech Innovations Ltd., the invoice number is INV-2023-0001, the currency is GBP, and the final payable amount is 3395.00 GBP.

| Result | Value |
|---|---|
| Model | `gemini-helium` |
| Document type | `invoice` |
| Answer status | `answered` |
| Validation status | `checks_passed` |

[Original image](data/samples/invoice_synth_0800.jpg) |
[Complete JSON response](artifacts/sample_outputs/invoice_synth_0800.json)


### Example 3: Office supplies invoice (INR)

<img src="data/samples/fixture_F01.png" alt="Office supplies invoice (INR)" width="440">

**Question:** What is the merchant name, invoice number and total payable amount?

**Actual Gemini response:**

> The merchant name is Northstar Demo Supplies, the invoice number is DEMO-INV-001, and the total payable amount is 2832.00 INR.

| Result | Value |
|---|---|
| Model | `gemini-helium` |
| Document type | `invoice` |
| Answer status | `answered` |
| Validation status | `checks_passed` |

[Original image](data/samples/fixture_F01.png) |
[Complete JSON response](artifacts/sample_outputs/fixture_F01.json)


### Example 4: Invoice with inconsistent total (EUR)

<img src="data/samples/fixture_F03.png" alt="Invoice with inconsistent total (EUR)" width="440">

**Question:** Is the printed grand total consistent with the subtotal and tax? Explain any difference.

**Actual Gemini response:**

> No. The printed grand total of 1790.00 EUR is not consistent with the subtotal and tax. The line items correctly sum to the subtotal of 1500.00 EUR (750.00 + 750.00), and the 18% tax is accurately calculated as 270.00 EUR (1500.00 x 0.18). Adding the subtotal and tax gives 1770.00 EUR, which is 20.00 EUR less than the printed grand total of 1790.00 EUR. No additional fees, adjustments, or rounding entries are printed to explain this 20.00 EUR difference.

| Result | Value |
|---|---|
| Model | `gemini-helium` |
| Document type | `invoice` |
| Answer status | `answered` |
| Validation status | `review_required` |

[Original image](data/samples/fixture_F03.png) |
[Complete JSON response](artifacts/sample_outputs/fixture_F03.json)


### Example 5: Invoice with missing number (GBP)

<img src="data/samples/fixture_F04.png" alt="Invoice with missing number (GBP)" width="440">

**Question:** What is the invoice number? If it is missing, state that clearly instead of guessing.

**Actual Gemini response:**

> The invoice number is missing. Under the 'Invoice number' heading, the document displays the placeholder text 'Not provided'.

| Result | Value |
|---|---|
| Model | `gemini-helium` |
| Document type | `invoice` |
| Answer status | `unanswerable` |
| Validation status | `review_required` |

[Original image](data/samples/fixture_F04.png) |
[Complete JSON response](artifacts/sample_outputs/fixture_F04.json)


### Example 6: Unsupported document - study timetable

<img src="data/samples/fixture_F06.png" alt="Unsupported document - study timetable" width="440">

**Question:** Does this image contain a financial transaction?

**Actual Gemini response:**

> No. The image displays a weekly study plan listing study topics from Monday through Friday and contains no financial transaction, receipt, or invoice information.

| Result | Value |
|---|---|
| Model | `gemini-helium` |
| Document type | `other` |
| Answer status | `answered` |
| Validation status | `unsupported_document` |

[Original image](data/samples/fixture_F06.png) |
[Complete JSON response](artifacts/sample_outputs/fixture_F06.json)


## Prompt Engineering

Two extraction prompt versions were evaluated on the same
10-image development benchmark.

| Metric | V1 | Refined V2 |
|---|---:|---:|
| Attempted images | 10 | 10 |
| Schema-valid responses | 8 | 6 |
| End-to-end field accuracy | 60.00% | 66.00% |
| Field accuracy on valid responses | 81.08% | 97.06% |

To reduce the effect of provider failures, an additional
comparison used only the four images successfully processed
by both prompt versions.

| Matched-image comparison | V1 | V2 |
|---|---:|---:|
| Correct fields | 17/21 | 21/21 |
| Field accuracy | 80.95% | 100.0% |

Refinements improved instructions for merchant names,
transaction dates, document classification, missing
information, and evidence-based extraction.

V2 was selected and frozen before held-out evaluation.

The matched comparison is small and should not be interpreted
as statistically conclusive.

[Development comparison report](artifacts/evaluation/development_comparison.json)

## Benchmark Dataset

The frozen evaluation benchmark contains 30 distinct images:

- 10 development images for prompt refinement.
- 20 held-out images for independent evaluation.

The benchmark incorporates real scanned receipts,
synthetic invoices and receipts, original challenge
fixtures, and unrelated images.

No model fine-tuning was performed. The dataset is used
for evaluation of a pretrained multimodal model.

### Held-out Evaluation Results

| Metric | Result |
|---|---:|
| Planned held-out images | 20 |
| Attempted images | 16 |
| Schema-valid live responses | 11 |
| Extraction failures | 5 |
| Images not yet attempted | 4 |
| Attempted coverage | 80.0% |
| Successful-response rate | 68.75% |
| End-to-end field accuracy | 77/102 (75.49%) |
| Field accuracy on valid responses | 77/77 (100.0%) |
| End-to-end behavior accuracy | 16/20 (80.0%) |
| Behavior accuracy on valid responses | 16/16 (100.0%) |
| Complete case passes | 11/16 |

The 100% valid-response field accuracy applies only
to scored fields in the 11 successful held-out responses.

It is not a claim of perfect model accuracy or perfect
end-to-end reliability.

The five extraction failures comprise three provider
availability errors, one transport error, and one rate-limit
error. Four planned images remain unattempted.

Therefore, the full 20-image held-out evaluation is
explicitly incomplete.

[Held-out evaluation report](artifacts/evaluation/heldout_summary.json)

## Uncertainty and Human Review

### Inconsistent financial total

A synthetic challenge invoice contains:

- Printed subtotal: EUR 1500.00
- Printed tax: EUR 270.00
- Printed grand total: EUR 1790.00
- Independently calculated total: EUR 1770.00
- Difference: EUR 20.00

BillLens AI retains the original printed amount,
identifies the discrepancy, and requires human review.

### Missing invoice number

Another challenge invoice explicitly displays
"Not provided" instead of an invoice number.

The system returns a null invoice number rather than
inventing one and raises a human-review warning.

### Unsupported document

A study timetable is correctly identified as a
non-financial document without inventing transaction data.

These examples demonstrate the distinction between
visual extraction, independent arithmetic checking,
and uncertainty-aware handling.

## Testing

Run the automated test suite:

```powershell
python -m pytest -q
```

Verified result: **114 tests passed.**

The suite covers:

- Configuration and secret handling.
- Image format, size, and dimension validation.
- Prompt construction and response schemas.
- Extraction and provider-error handling.
- Numerical consistency checking.
- Evaluation scoring.
- Streamlit integration.
- Upload authorization.
- Saved-response integrity.
- All six public demonstrations without live API calls.

The automated tests are not equivalent to 114 live
Gemini inference requests.

## Project Structure

```text
BillLens-AI/
|-- app.py
|-- src/
|   |-- config.py
|   |-- demo.py
|   |-- extraction.py
|   |-- image_processing.py
|   |-- prompts.py
|   |-- schemas.py
|   `-- validation.py
|-- evaluation/
|   `-- scoring.py
|-- scripts/
|-- tests/
|-- data/
|   `-- samples/
|-- artifacts/
|   |-- sample_outputs/
|   `-- evaluation/
|-- .env.example
|-- .gitignore
|-- requirements.txt
|-- requirements-dev.txt
|-- requirements-lock.txt
|-- development_tracker.md
`-- README.md
```

## Evaluation Reproducibility

The public repository includes the application,
automated tests, six verified example images,
saved responses, dataset-preparation scripts,
benchmark runner, scoring logic, and aggregate reports.

The original frozen benchmark manifest, private images,
and raw evaluation records are intentionally excluded.

To reproduce the full original benchmark, authorized
access to its local frozen manifest and source images is
required.

With those prerequisites available, the held-out runner is:

```powershell
python -m scripts.run_benchmark --split heldout --run-id heldout-v2 --approve-heldout
```

Run identifiers and benchmark hashes protect the integrity
of existing evaluation records.

The six public demonstrations and automated regression
tests can be reproduced independently of private benchmark
files.

## Privacy and Security

- API keys are loaded from local environment configuration.
- Uploaded files are checked before inference.
- Image metadata is removed during preparation.
- Live analysis requires user authorization.
- Private receipt images and evaluation logs are excluded
  from Git.
- The public demonstrations use synthetic documents.
- Saved example files and responses are integrity-checked.

Users should upload only documents they are authorized
to process. Live analysis sends the image and question
to the configured AI provider.

## Limitations

- Vision-language models may misread text or document layouts.
- API availability, quotas, and latency affect live analysis.
- Extremely degraded or cropped receipts may be unreadable.
- Arithmetic consistency does not establish document
  authenticity or guarantee extraction correctness.
- Numerical checks are skipped when required inputs are absent.
- The held-out benchmark is small and partially incomplete.
- Free-text answers are reviewed separately from structured
  field scoring. The six public answers were visually
  reviewed against their images, but full benchmark
  answer review remains incomplete.
- Image URLs and PDF uploads are outside the current scope.

## Dataset Sources and Attribution

- [ICDAR2019-SROIE](https://huggingface.co/datasets/jsdnrs/ICDAR2019-SROIE)
- [InvoiceOCR-Synth](https://huggingface.co/datasets/alamgirqazi/invoice-ocr-synthetic)
- Original BillLens AI synthetic challenge fixtures.

Detailed attribution and public demonstration source
identifiers are available in:

[data/samples/README.md](data/samples/README.md)

## Author

**Vedant Anil Joshi**

AI-8 - Multi-Modal AI

Valentius Kryptix
