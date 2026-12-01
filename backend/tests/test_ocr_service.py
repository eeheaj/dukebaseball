from datetime import date

import pytest

from app.services.ocr_service import _find_date, parse_receipt_text

SAMPLE = """\
CHICK-FIL-A DURHAM
123 Main St
10/14/2026 12:31 PM
Chicken Sandwich      45.00
Waffle Fries          18.50
Subtotal              63.50
Tax                    4.76
TOTAL                 68.26
VISA ****1234
"""


def test_parses_vendor_date_total():
    r = parse_receipt_text(SAMPLE)
    assert r.vendor == "CHICK-FIL-A DURHAM"
    assert r.purchase_date == date(2026, 10, 14)
    assert r.total == 68.26


def test_parses_line_items_and_skips_totals():
    r = parse_receipt_text(SAMPLE)
    assert [(i.description, i.amount) for i in r.line_items] == [
        ("Chicken Sandwich", 45.00),
        ("Waffle Fries", 18.50),
    ]


def test_empty_text():
    r = parse_receipt_text("")
    assert r.vendor is None and r.total is None and r.line_items == []


def _items(text):
    return [(i.description, i.amount, i.quantity) for i in parse_receipt_text(text).line_items]


def test_items_with_tax_flags_and_noise():
    text = "BULL CITY BURGER\nBurger 12.99 T\nFries $ 4.50 F\nShake 5.25 |\nSubtotal 22.74\nTax 1.70\nTotal 24.44\n"
    assert _items(text) == [("Burger", 12.99, None), ("Fries", 4.50, None), ("Shake", 5.25, None)]


def test_items_with_quantities_and_codes():
    text = "STORE\n2 Chicken Sandwich 9.98\n3x Lemonade 7.50\n004011 BANANAS 1.29\nWings 2 @ 7.99 15.98\nTOTAL 34.75\n"
    assert _items(text) == [
        ("Chicken Sandwich", 9.98, 2.0),
        ("Lemonade", 7.50, 3.0),
        ("BANANAS", 1.29, None),
        ("Wings", 15.98, 2.0),
    ]


def test_items_ocr_misreads_comma_and_split_lines():
    text = "SHOP\nBaseballs dozen\n45.00\nBatting Gloves 4,99\nGrip Tape 3.O0\nTOTAL 52.99\n"
    assert _items(text) == [("Baseballs dozen", 45.00, None), ("Batting Gloves", 4.99, None), ("Grip Tape", 3.00, None)]


def test_items_skip_discounts_payments_and_after_total():
    text = (
        "SHOP\nBat 89.99\nMember discount -10.00\nCoupon 5.00\nBall 5.00-\nTOTAL 79.99\n"
        "VISA 79.99\nRefund Policy Item 1.00\n"
    )
    assert _items(text) == [("Bat", 89.99, None)]


def test_header_lines_are_not_items():
    text = "CHICK-FIL-A\n123 Main St Durham NC 27701\n(919) 555-1234\n10/14/2026 12:31 PM\nNuggets 6.49\nTOTAL 6.94\n"
    assert _items(text) == [("Nuggets", 6.49, None)]


# --- vendor ---

def test_vendor_skips_greeting_address_and_phone():
    text = "WELCOME TO\nBULL CITY BURGER\n107 E Parrish St\nDurham NC 27701\n(919) 680-2333\nTOTAL 38.41"
    assert parse_receipt_text(text).vendor == "BULL CITY BURGER"


def test_vendor_uses_partner_spelling_when_close():
    text = "~=#\nBULL CITY BURGER & BREWERY\nTOTAL 38.41"
    assert parse_receipt_text(text, ["Bull City Burger and Brewery", "Durham Bagel"]).vendor == (
        "Bull City Burger and Brewery"
    )


def test_vendor_keeps_ocr_text_when_no_partner_matches():
    assert parse_receipt_text("TARGET\nTOTAL 9.99", ["Durham Bagel"]).vendor == "TARGET"


# --- date ---

@pytest.mark.parametrize(
    "line",
    [
        "10/14/2026 12:31 PM",
        "10-14-2026",
        "10.14.26",
        "2026-10-14",
        "Oct 14, 2026 12:31 PM",
        "October 14 2026",
        "14 Oct 2026",
        "1O/l4/2026",  # O/l misread as digits
        "14/10/2026",  # day first
    ],
)
def test_date_formats(line):
    assert _find_date(f"STORE\n{line}\nTOTAL 1.00", today=date(2026, 11, 30)) == date(2026, 10, 14)


def test_date_skips_future_dates_and_prices():
    text = "Expires 12/31/2030\nMay 25.00\n10/14/2026"
    assert _find_date(text, today=date(2026, 11, 30)) == date(2026, 10, 14)


# --- total ---

@pytest.mark.parametrize(
    "text, total",
    [
        ("Subtotal 35.73\nTax 2.68\nAMOUNT DUE 38.41\nVISA 38.41", 38.41),
        ("Subtotal 35.73\nBalance Due $38.41", 38.41),
        ("Subtotal 35.73\nT0TAL 38 .41", 38.41),  # OCR misreads
        ("TOTAL 1,234.50", 1234.50),
        ("TOTAL 38.41\nTotal Savings 5.00\nTotal Items 3", 38.41),
        ("Burger 25.98\nSubtotal 35.73\nTax 2.68\nVISA ****1234", 38.41),  # subtotal + tax
        ("Burger 25.98\nTax 2.68\nCash 50.00\nChange 11.59\nVISA 38.41", 38.41),  # largest, not cash
        ("Burger 25.98\nFries 4.50", 30.48),  # items added up
        ("Shake §.25\nTOTAL 3§.41", 35.41),  # § misread for 5
    ],
)
def test_total(text, total):
    assert parse_receipt_text(text).total == total
