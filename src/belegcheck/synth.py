"""Synthetic German invoices for training and development.

`make_invoice` invents a realistic invoice (seller, buyer, items, totals, bank details) and
sometimes plants a mistake. `render_pdf` draws it with a randomly varied layout, so a model
cannot learn one template. The labels are what is PRINTED (what an extractor should read),
plus the list of planted mistakes (what the checking agent should catch).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from faker import Faker
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

CENT = Decimal("0.01")
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]

ITEMS = [
    ("Beratung (Stunde)", "Std.", 60, 180), ("Softwarelizenz Jahresabo", "Stk.", 99, 1900),
    ("Wartungspauschale", "Pausch.", 80, 900), ("Montage vor Ort", "Std.", 45, 95),
    ("Kopierpapier A4, 500 Blatt", "Pack", 3, 9), ("Toner schwarz", "Stk.", 35, 140),
    ("Laptop-Dockingstation", "Stk.", 89, 299), ("Bürostuhl ergonomisch", "Stk.", 180, 690),
    ("Fahrtkosten", "km", 0.3, 0.5), ("Schulung Mitarbeiter", "Tag", 450, 1400),
    ("Edelstahlschrauben M6", "Pack", 4, 25), ("Hydraulikschlauch 2 m", "Stk.", 18, 75),
    ("Kaffeebohnen 1 kg", "Stk.", 12, 28), ("Fachbuch Steuerrecht", "Stk.", 25, 89),
    ("Lebensmittel Catering", "Pers.", 12, 45), ("Reinigung Büroflächen", "m²", 1, 4),
    ("Webhosting (Monat)", "Monat", 5, 60), ("Reparatur Gabelstapler", "Std.", 70, 130),
    ("Transportpauschale", "Pausch.", 25, 250), ("Grafikdesign Logo", "Pausch.", 300, 2500),
]
REDUCED_RATE_ITEMS = {"Kopierpapier A4, 500 Blatt": False, "Kaffeebohnen 1 kg": True, "Fachbuch Steuerrecht": True,
                      "Lebensmittel Catering": True}

ERROR_TYPES = ("total_mismatch", "vat_mismatch", "invalid_iban", "invalid_vat_rate", "due_before_issue")


# ---------- check digits ----------
def iban_valid(iban: str) -> bool:
    s = iban.replace(" ", "").upper()
    if len(s) < 15 or not s[:2].isalpha():
        return False
    num = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(num) % 97 == 1


def make_german_iban(rng: random.Random) -> str:
    bban = "".join(str(rng.randint(0, 9)) for _ in range(18))  # 8-digit bank code + 10-digit account
    num = "".join(str(int(c, 36)) for c in bban + "DE00")
    return f"DE{98 - int(num) % 97:02d}{bban}"


def vat_id_valid(vat_id: str) -> bool:
    """German USt-IdNr: DE + 9 digits, last one an ISO 7064 MOD 11,10 check digit."""
    s = vat_id.replace(" ", "").upper()
    if not (s.startswith("DE") and len(s) == 11 and s[2:].isdigit()):
        return False
    return _vat_check_digit(s[2:10]) == int(s[10])


def _vat_check_digit(first8: str) -> int:
    product = 10
    for ch in first8:
        total = (int(ch) + product) % 10 or 10
        product = (2 * total) % 11
    return (11 - product) % 10


def make_vat_id(rng: random.Random) -> str:
    first8 = str(rng.randint(1, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(7))
    return f"DE{first8}{_vat_check_digit(first8)}"


# ---------- invoice model ----------
@dataclass
class Item:
    description: str
    unit: str
    quantity: Decimal
    unit_price: Decimal
    rate: int

    @property
    def net(self) -> Decimal:
        return (self.quantity * self.unit_price).quantize(CENT, ROUND_HALF_UP)


@dataclass
class Invoice:
    seller_name: str
    seller_address: list[str]
    seller_vat_id: str
    seller_contact: list[str]
    buyer_name: str
    buyer_address: list[str]
    invoice_number: str
    invoice_date: date
    due_date: date | None
    items: list[Item]
    iban: str
    bic: str
    bank: str
    currency: str = "EUR"
    errors: list[str] = field(default_factory=list)
    # printed totals (may differ from the true ones when a mistake is planted)
    printed_vat_by_rate: dict[int, Decimal] = field(default_factory=dict)
    printed_gross: Decimal | None = None

    def net_by_rate(self) -> dict[int, Decimal]:
        out: dict[int, Decimal] = {}
        for it in self.items:
            out[it.rate] = out.get(it.rate, Decimal(0)) + it.net
        return dict(sorted(out.items(), reverse=True))

    @property
    def net_total(self) -> Decimal:
        return sum((it.net for it in self.items), Decimal(0))

    def true_vat_by_rate(self) -> dict[int, Decimal]:
        return {r: (n * r / 100).quantize(CENT, ROUND_HALF_UP) for r, n in self.net_by_rate().items()}

    @property
    def vat_total(self) -> Decimal:
        return sum(self.printed_vat_by_rate.values(), Decimal(0))

    def labels(self) -> dict:
        """What is printed on the invoice: the extraction target."""
        return {
            "invoice_number": self.invoice_number,
            "invoice_date": self.invoice_date.isoformat(),
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "seller_name": self.seller_name,
            "seller_vat_id": self.seller_vat_id,
            "buyer_name": self.buyer_name,
            "currency": self.currency,
            "net_amount": str(self.net_total),
            "vat_amount": str(self.vat_total),
            "gross_amount": str(self.printed_gross),
            "iban": self.iban,
            "vat_rates": [str(r) for r in self.net_by_rate()],
        }


def _invoice_number(rng: random.Random, d: date) -> str:
    n = rng.randint(1, 99999)
    style = rng.randrange(6)
    return [f"RE-{d.year}-{n:05d}", f"{d.year}{d.month:02d}{n % 1000:03d}", f"R{n:06d}",
            f"{n}", f"INV-{d.strftime('%y%m')}-{n % 10000:04d}", f"{d.year}/{n % 10000:04d}"][style]


def make_invoice(rng: random.Random, fake: Faker, error_rate: float = 0.25) -> Invoice:
    d = date(2023, 1, 1) + timedelta(days=rng.randint(0, 3 * 365))
    seller = fake.company()
    seller_addr = [fake.street_address(), f"{fake.postcode()} {fake.city()}"]
    if rng.random() < 0.6:
        buyer = fake.company()
    else:
        buyer = f"{fake.first_name()} {fake.last_name()}"
    buyer_addr = [fake.street_address(), f"{fake.postcode()} {fake.city()}"]
    items = []
    for desc, unit, lo, hi in rng.sample(ITEMS, rng.randint(1, 8)):
        reduced = REDUCED_RATE_ITEMS.get(desc, False)
        qty = Decimal(rng.choice([1, 1, 1, 2, 3, 4, 5, 8, 10, 12, 20, 25, 40, 100]))
        if unit in ("Std.", "km", "m²") and rng.random() < 0.5:
            qty = Decimal(str(round(rng.uniform(0.5, 40), 1)))
        price = Decimal(str(round(rng.uniform(lo, hi), 2)))
        items.append(Item(desc, unit, qty, price, 7 if reduced else 19))
    due = d + timedelta(days=rng.choice([7, 10, 14, 14, 30, 30])) if rng.random() < 0.7 else None
    inv = Invoice(
        seller_name=seller, seller_address=seller_addr, seller_vat_id=make_vat_id(rng),
        seller_contact=[f"Tel. {fake.phone_number()}", fake.company_email()],
        buyer_name=buyer, buyer_address=buyer_addr, invoice_number=_invoice_number(rng, d),
        invoice_date=d, due_date=due, items=items, iban=make_german_iban(rng),
        bic=fake.swift(length=11), bank=rng.choice(["Sparkasse", "Volksbank", "Commerzbank", "Deutsche Bank",
                                                      "Postbank", "Raiffeisenbank", "HypoVereinsbank"]),
    )
    if rng.random() < error_rate:
        inv.errors.append(rng.choice(ERROR_TYPES))
    _apply_errors(inv, rng)
    return inv


def _apply_errors(inv: Invoice, rng: random.Random) -> None:
    if "invalid_vat_rate" in inv.errors:
        wrong = rng.choice([16, 5, 17, 21])
        rng.choice(inv.items).rate = wrong
    inv.printed_vat_by_rate = inv.true_vat_by_rate()
    if "vat_mismatch" in inv.errors:
        r = rng.choice(list(inv.printed_vat_by_rate))
        delta = Decimal(rng.choice([1, -1])) * Decimal(str(round(rng.uniform(0.5, 40), 2)))
        inv.printed_vat_by_rate[r] = max(Decimal("0.01"), inv.printed_vat_by_rate[r] + delta)
    gross = inv.net_total + inv.vat_total
    if "total_mismatch" in inv.errors:
        gross += Decimal(rng.choice([1, -1])) * Decimal(str(rng.choice([0.01, 1, 9, 10, 90, 100, round(rng.uniform(1, 300), 2)])))
    inv.printed_gross = gross.quantize(CENT)
    if "invalid_iban" in inv.errors:
        s = list(inv.iban)
        i = rng.randrange(4, len(s))
        s[i] = str((int(s[i]) + rng.randint(1, 9)) % 10)
        inv.iban = "".join(s)
        if iban_valid(inv.iban):  # extremely rare: the change kept the checksum valid
            inv.errors.remove("invalid_iban")
    if "due_before_issue" in inv.errors:
        inv.due_date = inv.invoice_date - timedelta(days=rng.randint(1, 20))


# ---------- formatting ----------
def fmt_money(v: Decimal, style: int) -> str:
    en = f"{v:,.2f}"
    de = en.replace(",", "X").replace(".", ",").replace("X", ".")
    return [f"{de} €", f"EUR {de}", f"{de} EUR", de][style]


def fmt_date(d: date, style: int) -> str:
    return [d.strftime("%d.%m.%Y"), f"{d.day}. {MONTHS[d.month - 1]} {d.year}", d.strftime("%d.%m.%Y")][style]


def fmt_iban(iban: str, spaced: bool) -> str:
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4)) if spaced else iban


def fmt_qty(q: Decimal) -> str:
    return f"{q:f}".replace(".", ",") if q != q.to_integral() else str(int(q))


# ---------- rendering ----------
@dataclass
class Layout:
    font: str
    seller_right: bool
    money_style: int
    date_style: int
    iban_spaced: bool
    number_label: str
    date_label: str
    due_label: str
    net_label: str
    vat_label: str  # format with {rate}
    gross_label: str
    vatid_label: str
    title: str
    show_unit: bool
    table_lines: bool

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def random_layout(rng: random.Random) -> Layout:
    return Layout(
        font=rng.choice(["Helvetica", "Helvetica", "Times-Roman", "Courier"]),
        seller_right=rng.random() < 0.5,
        money_style=rng.randrange(4),
        date_style=rng.randrange(3),
        iban_spaced=rng.random() < 0.6,
        number_label=rng.choice(["Rechnungsnummer:", "Rechnung Nr.", "Rechnungs-Nr.:", "Beleg-Nr.:", "Nr.:"]),
        date_label=rng.choice(["Rechnungsdatum:", "Datum:", "Rechnungsdatum", "Ausgestellt am:"]),
        due_label=rng.choice(["Fällig am:", "Zahlbar bis:", "Zahlungsziel:", "Bitte zahlen Sie bis zum"]),
        net_label=rng.choice(["Nettobetrag", "Summe netto", "Zwischensumme (netto)", "Gesamt netto"]),
        vat_label=rng.choice(["zzgl. {rate} % USt.", "MwSt. {rate} %", "Umsatzsteuer {rate}%", "{rate}% MwSt."]),
        gross_label=rng.choice(["Gesamtbetrag", "Rechnungsbetrag", "Summe brutto", "Zu zahlen", "Endbetrag"]),
        vatid_label=rng.choice(["USt-IdNr.:", "Umsatzsteuer-ID:", "USt-ID:", "VAT ID:"]),
        title=rng.choice(["Rechnung", "RECHNUNG", "Rechnung", "Ihre Rechnung"]),
        show_unit=rng.random() < 0.6,
        table_lines=rng.random() < 0.5,
    )


def render_pdf(inv: Invoice, layout: Layout, path: str) -> None:
    c = canvas.Canvas(path, pagesize=A4)
    c.setTitle(f"{layout.title} {inv.invoice_number}")
    W, H = A4
    f, fb = layout.font, _bold(layout.font)
    left, right = 20 * mm, W - 20 * mm

    # seller block
    c.setFont(fb, 13)
    sx = right if layout.seller_right else left
    draw = c.drawRightString if layout.seller_right else c.drawString
    draw(sx, H - 22 * mm, inv.seller_name)
    c.setFont(f, 8.5)
    for i, line in enumerate(inv.seller_address + inv.seller_contact):
        draw(sx, H - 28 * mm - i * 4 * mm, line)

    # buyer address window
    c.setFont(f, 7)
    c.drawString(left, H - 50 * mm, f"{inv.seller_name} · {inv.seller_address[0]} · {inv.seller_address[1]}")
    c.setFont(f, 10)
    for i, line in enumerate([inv.buyer_name] + inv.buyer_address):
        c.drawString(left, H - 56 * mm - i * 4.8 * mm, line)

    # meta block
    meta = [(layout.number_label, inv.invoice_number), (layout.date_label, fmt_date(inv.invoice_date, layout.date_style))]
    c.setFont(f, 9.5)
    for i, (k, v) in enumerate(meta):
        y = H - 56 * mm - i * 5 * mm
        c.drawString(125 * mm, y, k)
        c.drawRightString(right, y, v)

    c.setFont(fb, 16)
    c.drawString(left, H - 85 * mm, f"{layout.title}" if "Nr" in layout.number_label else f"{layout.title} {inv.invoice_number}")

    # items table
    y = H - 98 * mm
    # x positions: Pos. and Beschreibung left-aligned; the number columns right-aligned at their x
    cols = [left, left + 12 * mm, left + 100 * mm, left + 127 * mm, left + 143 * mm, right]
    c.setFont(fb, 9)
    headers = ["Pos.", "Beschreibung", "Menge", "Einzelpreis", "USt.", "Gesamt"]
    for x, h in zip(cols[:2], headers[:2]):
        c.drawString(x, y, h)
    for x, h in zip(cols[2:], headers[2:]):
        c.drawRightString(x, y, h)
    y -= 2 * mm
    if layout.table_lines:
        c.line(left, y, right, y)
    y -= 5 * mm
    c.setFont(f, 9)
    for n, it in enumerate(inv.items, 1):
        qty = fmt_qty(it.quantity) + (f" {it.unit}" if layout.show_unit else "")
        c.drawString(cols[0], y, str(n))
        c.drawString(cols[1], y, it.description)
        c.drawRightString(cols[2], y, qty)
        c.drawRightString(cols[3], y, fmt_money(it.unit_price, 3))
        c.drawRightString(cols[4], y, f"{it.rate} %")
        c.drawRightString(cols[5], y, fmt_money(it.net, 3))
        y -= 6 * mm
    if layout.table_lines:
        c.line(left, y + 3 * mm, right, y + 3 * mm)

    # totals
    y -= 4 * mm
    lx = 115 * mm
    c.setFont(f, 9.5)
    c.drawString(lx, y, layout.net_label)
    c.drawRightString(right, y, fmt_money(inv.net_total, layout.money_style))
    for r, v in inv.printed_vat_by_rate.items():
        y -= 5.5 * mm
        c.drawString(lx, y, layout.vat_label.format(rate=r))
        c.drawRightString(right, y, fmt_money(v, layout.money_style))
    if len(inv.printed_vat_by_rate) > 1:  # several rates: also print the VAT total (it is a label)
        y -= 5.5 * mm
        c.drawString(lx, y, "Summe USt.")
        c.drawRightString(right, y, fmt_money(inv.vat_total, layout.money_style))
    y -= 7 * mm
    c.setFont(fb, 11)
    c.drawString(lx, y, layout.gross_label)
    c.drawRightString(right, y, fmt_money(inv.printed_gross, layout.money_style))

    # payment terms
    y -= 16 * mm
    c.setFont(f, 9.5)
    if inv.due_date:
        c.drawString(left, y, f"{layout.due_label} {fmt_date(inv.due_date, layout.date_style)}")
    else:
        c.drawString(left, y, "Zahlbar sofort ohne Abzug.")
    c.drawString(left, y - 5 * mm, "Vielen Dank für Ihren Auftrag!")

    # footer
    c.setFont(f, 7.5)
    fy = 24 * mm
    c.line(left, fy + 5 * mm, right, fy + 5 * mm)
    c.drawString(left, fy, f"{inv.seller_name} · {inv.seller_address[0]} · {inv.seller_address[1]}")
    c.drawString(left, fy - 4 * mm, f"{layout.vatid_label} {inv.seller_vat_id}")
    c.drawString(left, fy - 8 * mm, f"{inv.bank} · IBAN: {fmt_iban(inv.iban, layout.iban_spaced)} · BIC: {inv.bic}")
    c.showPage()
    c.save()


def _bold(font: str) -> str:
    return {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold", "Courier": "Courier-Bold"}[font]
