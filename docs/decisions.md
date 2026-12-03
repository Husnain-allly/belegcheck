# Decisions

## 001: Real test set from the ZUGFeRD corpus, used for testing only
Hybrid e-invoices (ZUGFeRD / Factur-X) carry the invoice as XML inside the PDF, so the
correct answers come for free. Source: [ZUGFeRD/corpus](https://github.com/ZUGFeRD/corpus)
(Apache-2.0). Of 151 PDFs, **42 unique German invoices** remain after removing:
66 other versions of the same sample invoices, 25 deliberately invalid files (`fail/`
folders), 15 non-German sellers, 1 without XML, and 2 whose XML does not match the printed PDF.
The test set is small, so later results get confidence intervals, and it is never used
for tuning.

## 002: Only score fields that are printed on the page
The embedded XML does not always match the visible PDF (example: `acme_invoice-42`, XML
says "Seller Inc.", total 119.00; the page says Acme GmbH, 1,420.00 net). A model that
reads the page correctly would be marked wrong. So each label gets a `visible` flag
(the value, in German or English number/date formats, appears in the PDF text) and only
visible fields are scored. Invoices whose total is not printed are dropped.
Coverage: e.g. gross amount 42/42, IBAN 16/17, invoice number 39/42.

## 003: Synthetic training and dev data with planted mistakes
2,000 train + 300 dev invoices from a generator (Faker de_DE, ReportLab): 1-8 items at
19 % / 7 % VAT, valid German IBANs and VAT IDs (real check-digit algorithms), randomised
layout (3 fonts, seller left/right, 5 wordings each for number, date, totals, 4 money
formats, written-out German months). About 25 % get one planted mistake (wrong total,
wrong VAT amount, invalid IBAN, impossible VAT rate, due date before issue date) and 3 %
are duplicates of an earlier invoice in a new layout. Labels are what is printed; a test
checks every label appears in the PDF text (2,300/2,300).
Limits: clean digital PDFs only so far; photo/scan noise comes with the vision models (step 3).
