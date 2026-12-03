"""Build the REAL test set from the ZUGFeRD corpus.

For every PDF with an embedded invoice XML: parse the XML (= correct answers), keep German
invoices that a reader could actually extract from, drop duplicates, write labels.

    python scripts/build_test_set.py
Output: data/testset/labels.jsonl, data/testset/summary.json
"""

from __future__ import annotations

import collections
import json
from pathlib import Path

from pypdf import PdfReader

from belegcheck.einvoice import FIELDS, embedded_xml, file_hash, parse_xml, pdf_info
from belegcheck.textmatch import is_visible

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/raw/zugferd-corpus"
OUT = ROOT / "data/testset"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    reasons = collections.Counter()
    seen_hash, seen_key = set(), set()
    rows = []
    for pdf in sorted(CORPUS.rglob("*.pdf")):
        rel = pdf.relative_to(CORPUS).as_posix()
        if "/fail/" in f"/{rel}":
            reasons["deliberately invalid (fail folder)"] += 1
            continue
        h = file_hash(pdf)
        if h in seen_hash:
            reasons["duplicate file"] += 1
            continue
        seen_hash.add(h)
        try:
            xml = embedded_xml(pdf)
        except Exception:
            reasons["unreadable pdf"] += 1
            continue
        if xml is None:
            reasons["no embedded xml"] += 1
            continue
        try:
            inv = parse_xml(xml)
        except Exception:
            reasons["xml parse error"] += 1
            continue
        if inv.seller_country != "DE":
            reasons[f"seller not German ({inv.seller_country})"] += 1
            continue
        f = inv.fields
        if not (f.invoice_number and f.gross_amount):
            reasons["missing number or total"] += 1
            continue
        info = pdf_info(pdf)
        if info["text_chars"] < 50:
            reasons["no text layer (scan)"] += 1  # kept out for now; scans are tested via photos later
            continue
        key = (f.seller_name, f.invoice_number, f.gross_amount, f.invoice_date)
        if key in seen_key:
            reasons["same invoice, other version"] += 1
            continue
        text = "\n".join((p.extract_text() or "") for p in PdfReader(str(pdf)).pages)
        visible = {k: is_visible(k, getattr(f, k), text) for k in FIELDS}
        if not visible["gross_amount"]:
            reasons["total not printed (XML does not match PDF)"] += 1
            continue
        seen_key.add(key)
        rows.append({
            "id": f"real-{len(rows):03d}", "pdf": rel, "folder": rel.split("/")[0], "flavour": inv.flavour,
            "doc_type": inv.doc_type, "pages": info["pages"], "labels": f.to_dict(),
            "visible": visible,  # only fields marked True are scored
        })

    with open(OUT / "labels.jsonl", "w") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    coverage = {k: f'{sum(1 for r in rows if r["visible"][k])} printed / {sum(1 for r in rows if r["visible"][k] is not None)} labelled'
                for k in FIELDS}
    summary = {
        "kept": len(rows),
        "dropped": dict(reasons.most_common()),
        "by_flavour": dict(collections.Counter(r["flavour"] for r in rows)),
        "by_doc_type": dict(collections.Counter(r["doc_type"] for r in rows)),
        "pages": dict(collections.Counter(r["pages"] for r in rows)),
        "field_coverage": coverage,
        "vat_rates": dict(collections.Counter(",".join(r["labels"]["vat_rates"]) for r in rows)),
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
