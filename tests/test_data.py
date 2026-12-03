import random
from decimal import Decimal

from faker import Faker
from pypdf import PdfReader

from belegcheck.einvoice import money, parse_xml
from belegcheck.synth import (iban_valid, make_german_iban, make_invoice, make_vat_id, random_layout, render_pdf,
                              vat_id_valid)
from belegcheck.textmatch import amount_forms, is_visible

CII = b"""<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
  xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
  xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
 <rsm:ExchangedDocument><ram:ID>RE-42</ram:ID><ram:TypeCode>380</ram:TypeCode>
  <ram:IssueDateTime><udt:DateTimeString format="102">20240131</udt:DateTimeString></ram:IssueDateTime></rsm:ExchangedDocument>
 <rsm:SupplyChainTradeTransaction>
  <ram:ApplicableHeaderTradeAgreement>
   <ram:SellerTradeParty><ram:Name>Acme GmbH</ram:Name>
    <ram:PostalTradeAddress><ram:CountryID>DE</ram:CountryID></ram:PostalTradeAddress>
    <ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">DE123456789</ram:ID></ram:SpecifiedTaxRegistration></ram:SellerTradeParty>
   <ram:BuyerTradeParty><ram:Name>Kunde AG</ram:Name></ram:BuyerTradeParty>
  </ram:ApplicableHeaderTradeAgreement>
  <ram:ApplicableHeaderTradeSettlement>
   <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
   <ram:SpecifiedTradeSettlementPaymentMeans><ram:PayeePartyCreditorFinancialAccount><ram:IBANID>DE02120300000000202051</ram:IBANID></ram:PayeePartyCreditorFinancialAccount></ram:SpecifiedTradeSettlementPaymentMeans>
   <ram:ApplicableTradeTax><ram:RateApplicablePercent>19.00</ram:RateApplicablePercent></ram:ApplicableTradeTax>
   <ram:ApplicableTradeTax><ram:RateApplicablePercent>7</ram:RateApplicablePercent></ram:ApplicableTradeTax>
   <ram:SpecifiedTradePaymentTerms><ram:DueDateDateTime><udt:DateTimeString format="102">20240214</udt:DateTimeString></ram:DueDateDateTime></ram:SpecifiedTradePaymentTerms>
   <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    <ram:TaxBasisTotalAmount>1420.00</ram:TaxBasisTotalAmount>
    <ram:TaxTotalAmount currencyID="EUR">269.8</ram:TaxTotalAmount>
    <ram:GrandTotalAmount>1689.80</ram:GrandTotalAmount>
   </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
  </ram:ApplicableHeaderTradeSettlement>
 </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>"""


def test_parse_cii():
    inv = parse_xml(CII)
    f = inv.fields
    assert (inv.flavour, inv.doc_type, inv.seller_country) == ("cii", "380", "DE")
    assert f.invoice_number == "RE-42" and f.invoice_date == "2024-01-31" and f.due_date == "2024-02-14"
    assert f.seller_name == "Acme GmbH" and f.seller_vat_id == "DE123456789" and f.buyer_name == "Kunde AG"
    assert (f.net_amount, f.vat_amount, f.gross_amount) == ("1420.00", "269.80", "1689.80")
    assert f.iban == "DE02120300000000202051" and f.vat_rates == ["19", "7"]


def test_money_and_visibility():
    assert money("269.8") == "269.80" and money("x") is None
    assert "1.689,80" in amount_forms("1689.80")
    text = "Rechnungsbetrag 1.689,80 €  Datum: 31.01.2024  IBAN DE02 1203 0000 0000 2020 51  19 % USt"
    assert is_visible("gross_amount", "1689.80", text)
    assert is_visible("invoice_date", "2024-01-31", text)
    assert is_visible("iban", "DE02120300000000202051", text)
    assert not is_visible("net_amount", "1420.00", text)
    assert is_visible("due_date", None, text) is None


def test_check_digits():
    rng = random.Random(0)
    assert iban_valid("DE02120300000000202051") and not iban_valid("DE02120300000000202052")
    assert all(iban_valid(make_german_iban(rng)) for _ in range(200))
    assert vat_id_valid("DE136695976") and not vat_id_valid("DE136695977")
    assert all(vat_id_valid(make_vat_id(rng)) for _ in range(200))


def test_synthetic_invoice_is_consistent_and_printed(tmp_path):
    rng, fake = random.Random(3), Faker("de_DE")
    fake.seed_instance(3)
    for i in range(30):
        inv = make_invoice(rng, fake, error_rate=0.5)
        lab = inv.labels()
        if not inv.errors:
            assert Decimal(lab["net_amount"]) + Decimal(lab["vat_amount"]) == Decimal(lab["gross_amount"])
            assert iban_valid(lab["iban"]) and set(lab["vat_rates"]) <= {"19", "7"}
        if "invalid_iban" in inv.errors:
            assert not iban_valid(lab["iban"])
        pdf = tmp_path / f"{i}.pdf"
        render_pdf(inv, random_layout(rng), str(pdf))
        text = PdfReader(str(pdf)).pages[0].extract_text()
        for k in ("invoice_number", "invoice_date", "due_date", "seller_name", "seller_vat_id", "buyer_name",
                  "net_amount", "vat_amount", "gross_amount", "iban"):
            assert is_visible(k, lab[k], text) in (True, None), (k, lab[k])
