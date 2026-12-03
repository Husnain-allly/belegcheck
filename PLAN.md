# BelegCheck: an AI agent that reads and checks German invoices

Upload a German invoice (PDF or photo). The AI extracts the important fields, checks its
own work, and sends anything suspicious to a person instead of guessing.

**CV line (goal):** "Fine-tuned a small open model that extracts German invoice data almost
as accurately as a large API model at a fraction of the cost; the agent catches its own
mistakes before a human sees them."

## What it shows (new compared to WerkFlow)

| Skill | Where |
|---|---|
| Document and vision AI | reading PDFs and photos |
| Fine-tuning an LLM | LoRA on a small open model vs. a big API model |
| Agent with tools | the model calls checks (math, IBAN, duplicates) and decides |
| German business data | XRechnung / ZUGFeRD e-invoices |
| Evaluation (again) | field accuracy, error catching, cost, speed |

## Fields to extract

Supplier name, supplier VAT ID, invoice number, invoice date, due date, net amount,
VAT rate(s), VAT amount, gross amount, currency, IBAN, buyer name.

## Data

- **Real test set:** ZUGFeRD/corpus on GitHub (Apache-2.0). These are real and sample
  German e-invoices: the PDF has the correct values as hidden XML inside, so we get the
  right answers for free. Used for **testing only**.
- **XRechnung test suite** (KoSIT, Apache-2.0): XML invoices, used to make extra PDFs.
- **Synthetic training set:** a generator that writes realistic German invoices with
  many layouts, fonts and some "photo" noise (blur, rotation). Some invoices get
  **planted mistakes**: wrong totals, invalid IBAN, wrong VAT rate, duplicates.
- Splits: train (synthetic) / dev (synthetic + some real) / test (real only, never tuned on).
- No real personal data. The demo uses sample invoices only.

## Steps

1. **Setup and data.** New repo, download the corpus, read the hidden XML, build the
   invoice generator, make the train/dev/test splits. Check how many real invoices we have.
2. **Measure first: baseline.** Classic OCR (Tesseract) + simple rules. Metrics:
   - field accuracy (per field, and "all fields correct" per invoice)
   - errors caught vs. false alarms
   - cost per invoice and time per invoice
3. **LLM extraction.** Compare:
   - PDF text + LLM (JSON output)
   - Vision model reading the page image
   - Small local model vs. large API model
4. **Fine-tuning.** LoRA-train a small vision or text model on the synthetic train set
   (on the M1 with MLX, or a free cloud GPU). Compare it with the big model on the real
   test set: accuracy, cost, speed.
5. **Agent and checks.** Tools the model can call:
   - net + VAT = gross; VAT rate is 19% or 7% (or noted exception)
   - IBAN check digits, VAT ID format, sensible dates
   - duplicate search (same supplier + number + amount)
   The agent then decides: **auto-approve**, or **send to human review with a reason**.
   Measure: how many planted mistakes it catches, and how often it raises a false alarm.
6. **App.** FastAPI + Next.js (reuse WerkFlow's design): upload, invoice next to the
   extracted fields with the source highlighted, review queue with approve/fix,
   export as CSV and XRechnung XML.
7. **Deploy.** Same AWS setup as WerkFlow (Lambda + Amplify), rate limits, uploads
   deleted after processing (GDPR-friendly).
8. **Write-up.** README with results tables, decision log, CV bullets, LinkedIn post,
   short demo video.

## Rules (same as WerkFlow)

- Numbers before features. Tune on train/dev, report on the real test set once.
- Keep results that did not work, and say why.
- Free or near-free: local models, free tiers, AWS credits.

## Rough time

About 3–4 weeks next to studies. Steps 1–3 first: they give the first real numbers.
