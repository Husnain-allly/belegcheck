"""Check whether a label value is actually printed in a document's text.

Used to keep the test set honest: a field only counts if a reader could see it on the page.
German formatting is common (1.234,50 and 31.01.2014), so each value is tried in several forms.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

MONTHS_DE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
             "November", "Dezember"]


def amount_forms(value: str) -> set[str]:
    try:
        d = Decimal(value)
    except (InvalidOperation, TypeError):
        return set()
    en = f"{d:,.2f}"                                   # 1,234.50
    de = en.replace(",", "X").replace(".", ",").replace("X", ".")  # 1.234,50
    return {de, en, f"{d:.2f}", f"{d:.2f}".replace(".", ",")}


def date_forms(iso: str) -> set[str]:
    try:
        y, m, d = iso.split("-")
    except ValueError:
        return {iso}
    month = MONTHS_DE[int(m) - 1]
    return {iso, f"{d}.{m}.{y}", f"{int(d)}.{int(m)}.{y}", f"{d}.{m}.{y[2:]}", f"{d}/{m}/{y}",
            f"{int(d)}. {month} {y}", f"{d}. {month} {y}"}


def normalise(text: str) -> tuple[str, str]:
    flat = " ".join(text.split())
    return flat, flat.replace(" ", "")


def is_visible(field: str, value, text: str) -> bool | None:
    """True/False if the value is (not) printed; None if there is no value to check."""
    if value in (None, "", []):
        return None
    flat, nospace = normalise(text)
    if field in ("net_amount", "vat_amount", "gross_amount"):
        forms = amount_forms(value)
    elif field in ("invoice_date", "due_date"):
        forms = date_forms(value)
    elif field == "vat_rates":
        return all(any(f"{r}{s}" in nospace for s in ("%", ",00%", ".00%", ",0%")) for r in value)
    else:
        forms = {str(value)}
    return any(f in flat or f.replace(" ", "") in nospace for f in forms if f)
