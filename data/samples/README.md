# Demonstration Data Attribution

The two invoice_synth_*.jpg images originate from:

InvoiceOCR-Synth: An annotation-noise-free synthetic dataset
of receipt and invoice images for document information extraction.

Authors:
Alamgir Munir Qazi, Jamal Abdul Nasir, Pratheesh Chambeth,
and Waqar Shahid Qureshi.

Source:
https://huggingface.co/datasets/alamgirqazi/invoice-ocr-synthetic

DOI: 10.57967/hf/9733

License:
Creative Commons Attribution 4.0 International (CC BY 4.0)
https://creativecommons.org/licenses/by/4.0/

The selected documents are synthetic benchmark images.
The exported image bytes are unchanged from the local
benchmark inputs. Corresponding actual Gemini responses
are available under artifacts/sample_outputs/.

Record identifiers and integrity hashes are recorded
in demo_manifest.json.

These documents are demonstrations, not genuine invoices
or financial obligations.

## Project-authored Demonstration Fixtures

The following images were generated specifically for BillLens AI:

- fixture_F01.png: Consistent office supplies invoice.
- fixture_F03.png: Invoice with a deliberate arithmetic discrepancy.
- fixture_F04.png: Invoice with a deliberately missing invoice number.
- fixture_F06.png: Non-financial study timetable.

These fixtures are original synthetic test documents and
are not sourced from InvoiceOCR-Synth.

Their accompanying JSON files contain actual saved Gemini
responses obtained during held-out evaluation.

