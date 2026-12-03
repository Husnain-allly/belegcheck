# BelegCheck: AI that reads and checks German invoices

Upload a German invoice. BelegCheck extracts the important fields, checks its own work
(totals, VAT rates, IBAN, duplicates) and sends anything suspicious to a person instead of
guessing. Built with honest evaluation: tuned on synthetic data, tested on real e-invoices.

> Status: **step 1 of 8 (data) done.** See [PLAN.md](PLAN.md).

## Data

| Set | Size | Source | Used for |
|---|---|---|---|
| Real test | 42 German invoices | [ZUGFeRD corpus](https://github.com/ZUGFeRD/corpus) (Apache-2.0), labels from the XML inside each PDF | final testing only |
| Synthetic train | 2,000 | own generator, ~25 % with a planted mistake, 3 % duplicates | training, fine-tuning |
| Synthetic dev | 300 | same generator, other seed | choosing models and prompts |

Fields: invoice number, invoice date, due date, seller, seller VAT ID, buyer, currency,
net, VAT, gross, IBAN, VAT rates. Why only printed fields are scored, and other choices:
[docs/decisions.md](docs/decisions.md).

## Quick start

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
git clone --depth 1 https://github.com/ZUGFeRD/corpus data/raw/zugferd-corpus
python scripts/build_test_set.py        # real test set -> data/testset/
python scripts/make_synthetic.py        # 2,000 train + 300 dev -> data/synthetic/ (6 s)
pytest
```

## License

Code: MIT. The test set labels are derived from the ZUGFeRD corpus (Apache-2.0).
