"""Generate synthetic German invoices (PDF + labels) for training and development.

    python scripts/make_synthetic.py --train 2000 --dev 300

Output: data/synthetic/{train,dev}/*.pdf and data/synthetic/{train,dev}.jsonl
Each label row: id, pdf, labels (what is printed), errors (planted mistakes), layout.
About 3% of invoices are duplicates of an earlier one in the same split (new layout).
"""

from __future__ import annotations

import argparse
import collections
import copy
import json
import random
from pathlib import Path

from faker import Faker

from belegcheck.synth import make_invoice, random_layout, render_pdf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/synthetic"


def build_split(name: str, n: int, seed: int, error_rate: float, dup_rate: float) -> collections.Counter:
    rng = random.Random(seed)
    fake = Faker("de_DE")
    fake.seed_instance(seed)
    folder = OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    made, counts = [], collections.Counter()
    with open(OUT / f"{name}.jsonl", "w") as fh:
        for i in range(n):
            doc_id = f"{name}-{i:05d}"
            dup_of = None
            if made and rng.random() < dup_rate:
                orig_id, orig = rng.choice(made)
                inv = copy.deepcopy(orig)
                inv.errors = ["duplicate"]
                dup_of = orig_id
            else:
                inv = make_invoice(rng, fake, error_rate)
                made.append((doc_id, inv))
            layout = random_layout(rng)
            pdf = folder / f"{doc_id}.pdf"
            render_pdf(inv, layout, str(pdf))
            row = {"id": doc_id, "pdf": pdf.relative_to(ROOT).as_posix(), "labels": inv.labels(),
                   "errors": inv.errors, "duplicate_of": dup_of, "layout": layout.to_dict()}
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            counts[inv.errors[0] if inv.errors else "clean"] += 1
    return counts


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--train", type=int, default=2000)
    p.add_argument("--dev", type=int, default=300)
    p.add_argument("--error-rate", type=float, default=0.25)
    p.add_argument("--dup-rate", type=float, default=0.03)
    args = p.parse_args()
    summary = {}
    for name, n, seed in (("train", args.train, 1), ("dev", args.dev, 2)):
        summary[name] = dict(build_split(name, n, seed, args.error_rate, args.dup_rate).most_common())
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
