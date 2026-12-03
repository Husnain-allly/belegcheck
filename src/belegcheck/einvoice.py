"""Read the machine-readable invoice (ground truth) embedded in ZUGFeRD / Factur-X / XRechnung PDFs.

Supports the three XML flavours found in the corpus:
- UN/CEFACT CII: ZUGFeRD 2.x / Factur-X / XRechnung-CII  (rsm:CrossIndustryInvoice)
- ZUGFeRD 1.0                                          (rsm:CrossIndustryDocument)
- UBL 2.1 Invoice / CreditNote                          (XRechnung-UBL, PEPPOL)

All three are reduced to the same `InvoiceFields`, the labels we evaluate extraction against.
Element names are matched by local name, so namespace versions do not matter.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from lxml import etree
from pypdf import PdfReader

FIELDS = (
    "invoice_number", "invoice_date", "due_date", "seller_name", "seller_vat_id", "buyer_name",
    "currency", "net_amount", "vat_amount", "gross_amount", "iban", "vat_rates",
)


@dataclass
class InvoiceFields:
    invoice_number: str | None = None
    invoice_date: str | None = None       # ISO yyyy-mm-dd
    due_date: str | None = None
    seller_name: str | None = None
    seller_vat_id: str | None = None
    buyer_name: str | None = None
    currency: str | None = None
    net_amount: str | None = None         # decimal as string, e.g. "1234.50"
    vat_amount: str | None = None
    gross_amount: str | None = None
    iban: str | None = None
    vat_rates: list[str] = field(default_factory=list)   # e.g. ["19", "7"]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ParsedInvoice:
    flavour: str          # "cii" | "zugferd1" | "ubl"
    doc_type: str | None  # 380 invoice, 381 credit note, ...
    seller_country: str | None
    fields: InvoiceFields


# ---------- helpers ----------
def _xp(node, path: str):
    """XPath with local names: 'a/b/c' -> */*[local-name()='a']/... ; '//' and '@attr' allowed."""
    parts = []
    for step in path.split("/"):
        if step == "":
            parts.append("")
        elif step.startswith("@") or step in (".", ".."):
            parts.append(step)
        else:
            name, _, pred = step.partition("[")
            parts.append(f"*[local-name()='{name}']" + (f"[{pred}" if pred else ""))
    return node.xpath("/".join(parts))


def _text(node, *paths: str) -> str | None:
    for p in paths:
        for hit in _xp(node, p):
            t = (hit if isinstance(hit, str) else hit.text or "").strip()
            if t:
                return " ".join(t.split())
    return None


def _date(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip()
    if len(v) == 8 and v.isdigit():  # CII format 102: yyyymmdd
        return f"{v[:4]}-{v[4:6]}-{v[6:]}"
    return v[:10]  # UBL: yyyy-mm-dd


def money(value) -> str | None:
    """Normalise an amount to a plain decimal string with 2 places ('1234.50')."""
    if value is None or value == "":
        return None
    try:
        return str(Decimal(str(value).replace(" ", "")).quantize(Decimal("0.01")))
    except InvalidOperation:
        return None


def rate(value) -> str | None:
    try:
        d = Decimal(str(value)).normalize()
    except (InvalidOperation, TypeError):
        return None
    return format(d, "f")


def _amount(node, name: str, currency: str | None) -> str | None:
    """Pick the amount in the invoice currency (CII may repeat TaxTotalAmount per currency)."""
    hits = _xp(node, f".//{name}")
    for h in hits:
        if currency and h.get("currencyID") not in (None, currency):
            continue
        return money(h.text)
    return money(hits[0].text) if hits else None


# ---------- parsers ----------
def parse_cii(root) -> ParsedInvoice:
    flavour = "zugferd1" if etree.QName(root).localname == "CrossIndustryDocument" else "cii"
    doc = (_xp(root, "ExchangedDocument") or _xp(root, "HeaderExchangedDocument") or [root])[0]
    trade = (_xp(root, "SupplyChainTradeTransaction") or [root])[0]
    seller = (_xp(trade, ".//SellerTradeParty") or [None])[0]
    buyer = (_xp(trade, ".//BuyerTradeParty") or [None])[0]
    settlement = (_xp(trade, ".//ApplicableHeaderTradeSettlement")
                  or _xp(trade, ".//ApplicableSupplyChainTradeSettlement") or [trade])[0]
    currency = _text(settlement, "InvoiceCurrencyCode")
    summ = (_xp(settlement, "SpecifiedTradeSettlementHeaderMonetarySummation")
            or _xp(settlement, "SpecifiedTradeSettlementMonetarySummation") or [settlement])[0]
    rates = []
    for tax in _xp(settlement, "ApplicableTradeTax"):
        r = rate(_text(tax, "RateApplicablePercent", "ApplicablePercent"))
        if r is not None and r not in rates:
            rates.append(r)
    f = InvoiceFields(
        invoice_number=_text(doc, "ID"),
        invoice_date=_date(_text(doc, "IssueDateTime/DateTimeString")),
        due_date=_date(_text(settlement, "SpecifiedTradePaymentTerms/DueDateDateTime/DateTimeString")),
        seller_name=_text(seller, "Name") if seller is not None else None,
        seller_vat_id=_text(seller, "SpecifiedTaxRegistration/ID[@schemeID='VA']") if seller is not None else None,
        buyer_name=_text(buyer, "Name") if buyer is not None else None,
        currency=currency,
        net_amount=_amount(summ, "TaxBasisTotalAmount", currency),
        vat_amount=_amount(summ, "TaxTotalAmount", currency),
        gross_amount=_amount(summ, "GrandTotalAmount", currency),
        iban=_text(settlement, ".//PayeePartyCreditorFinancialAccount/IBANID"),
        vat_rates=rates,
    )
    country = _text(seller, ".//PostalTradeAddress/CountryID") if seller is not None else None
    return ParsedInvoice(flavour, _text(doc, "TypeCode"), country, f)


def parse_ubl(root) -> ParsedInvoice:
    sup = (_xp(root, "AccountingSupplierParty/Party") or [None])[0]
    cus = (_xp(root, "AccountingCustomerParty/Party") or [None])[0]
    totals = (_xp(root, "LegalMonetaryTotal") or [root])[0]
    currency = _text(root, "DocumentCurrencyCode")

    def party_name(p):
        return None if p is None else _text(p, "PartyLegalEntity/RegistrationName", "PartyName/Name")

    rates = []
    for pct in _xp(root, "TaxTotal/TaxSubtotal/TaxCategory/Percent"):
        r = rate(pct.text)
        if r is not None and r not in rates:
            rates.append(r)
    vat = None
    for t in _xp(root, "TaxTotal/TaxAmount"):
        if not currency or t.get("currencyID") in (None, currency):
            vat = money(t.text)
            break
    f = InvoiceFields(
        invoice_number=_text(root, "ID"),
        invoice_date=_date(_text(root, "IssueDate")),
        due_date=_date(_text(root, "DueDate", "PaymentMeans/PaymentDueDate")),
        seller_name=party_name(sup),
        seller_vat_id=_text(sup, "PartyTaxScheme/CompanyID") if sup is not None else None,
        buyer_name=party_name(cus),
        currency=currency,
        net_amount=money(_text(totals, "TaxExclusiveAmount")),
        vat_amount=vat,
        gross_amount=money(_text(totals, "TaxInclusiveAmount")),
        iban=_text(root, "PaymentMeans/PayeeFinancialAccount/ID"),
        vat_rates=rates,
    )
    country = _text(sup, "PostalAddress/Country/IdentificationCode") if sup is not None else None
    doc_type = _text(root, "InvoiceTypeCode", "CreditNoteTypeCode")
    return ParsedInvoice("ubl", doc_type, country, f)


def parse_xml(data: bytes) -> ParsedInvoice:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    root = etree.fromstring(data, parser)
    name = etree.QName(root).localname
    if name in ("CrossIndustryInvoice", "CrossIndustryDocument"):
        return parse_cii(root)
    if name in ("Invoice", "CreditNote"):
        return parse_ubl(root)
    raise ValueError(f"unknown invoice XML root: {name}")


# ---------- PDF ----------
XML_NAMES = ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml", "order-x.xml")


def embedded_xml(pdf_path: str | Path) -> bytes | None:
    """Return the embedded invoice XML of a hybrid PDF, or None."""
    reader = PdfReader(str(pdf_path))
    atts = reader.attachments
    xmls = {k: v for k, v in atts.items() if k.lower().endswith(".xml")}
    if not xmls:
        return None
    for preferred in XML_NAMES:
        for k, v in xmls.items():
            if k.lower() == preferred:
                return v[0]
    return next(iter(xmls.values()))[0]


def pdf_info(pdf_path: str | Path) -> dict:
    """Page count and whether the PDF has a usable text layer (scans have none)."""
    reader = PdfReader(str(pdf_path))
    text = ""
    for page in reader.pages[:2]:
        try:
            text += page.extract_text() or ""
        except Exception:
            pass
    return {"pages": len(reader.pages), "text_chars": len(text.strip())}


def file_hash(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]

