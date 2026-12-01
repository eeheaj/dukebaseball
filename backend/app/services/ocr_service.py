import io
import os
import re
import shutil
from datetime import date, timedelta
from pathlib import Path

from app.config import get_settings
from app.schemas.receipt import LineItem, OcrResult
from app.services.matching_service import score

# OCR often reads the digits 0/1/5 as O/o/l/I/§.
_D = r"[\dOolI§]"
_DIGIT_FIX = str.maketrans("OolI§", "00115")

# A price at the end of a line. Allows "$ 4.99", "4,99", "4. 99", a trailing tax flag ("4.99 T",
# "4.99 FA") or OCR junk ("4.99 |"), and O/o/l/I misread as digits ("4.9O").
_PRICE_TAIL = re.compile(
    rf"(?P<neg>-)?\$?\s*(?P<amt>{_D}{{1,5}}\s?[.,]\s?{_D}{{2}})(?P<neg2>-)?(?:\s+[A-Za-z]{{1,2}})?[\s*#|)\]]*$"
)
# A money amount anywhere in a line: "68.26", "68 .26", "6O.26", "1,234.56", "4,99".
_AMOUNT_RE = re.compile(
    rf"(?<![\w.,])\$?\s*({_D}{{1,3}}(?:,{_D}{{3}})+\s?\.\s?{_D}{{2}}|{_D}{{1,5}}\s?[.,]\s?{_D}{{2}})(?![\d.,])"
)

# "Total" as OCR spells it (T0TAL, TOTA1), or "amount/balance due".
_TOTAL_KW = re.compile(r"\bt[o0]ta[l1i]\b|\b(?:amount|amt|balance)\s+due\b", re.IGNORECASE)
_SUBTOTAL_RE = re.compile(r"\bsub\s*-?\s*t[o0]ta[l1i]", re.IGNORECASE)
# "Total ..." lines that aren't the amount paid.
_NOT_TOTAL = re.compile(r"\b(?:savings?|saved|discounts?|items?|qty|count)\b|t[o0]ta[l1i]\s+tax", re.IGNORECASE)
_TAX_RE = re.compile(r"\btax\b", re.IGNORECASE)
# Totals-block amounts that aren't what was paid (a card payment line usually *is* the total).
_NOT_PAID = re.compile(r"\b(?:cash|change|tender(?:ed)?|tip|gratuity|savings|saved|coupon|discount)\b", re.IGNORECASE)

_MON = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
)
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_YEAR_END = r"(?!\d|[.,]\d)"  # so a price like "25.00" is never read as a year
# (pattern, what each group holds: y=year, m=month number, M=month name, d=day)
_DATE_RES = [
    (re.compile(rf"(?<!\d)({_D}{{4}})[-/.]({_D}{{1,2}})[-/.]({_D}{{1,2}})(?!\d)"), "ymd"),
    (re.compile(rf"(?<!\d)({_D}{{1,2}})[-/.]({_D}{{1,2}})[-/.]({_D}{{4}}|{_D}{{2}}){_YEAR_END}"), "mdy"),
    (re.compile(rf"\b{_MON}\s*({_D}{{1,2}})(?:st|nd|rd|th)?,?\s*'?({_D}{{4}}|{_D}{{2}}){_YEAR_END}", re.I), "Mdy"),
    (re.compile(rf"(?<!\d)({_D}{{1,2}})\s*{_MON},?\s*({_D}{{4}}){_YEAR_END}", re.I), "dMy"),
]

# Top-of-receipt lines that are never the store name.
_NOT_VENDOR = re.compile(
    r"welcome|thank|receipt|invoice|\bstore\s*(?:#|no\b)|\bph(?:one)?\b|\btel\b|www\.|\.com\b|https?:|"
    r"\b(?:cashier|server|table|order|check|ticket|guest|date|time)\b",
    re.IGNORECASE,
)
_ADDRESS = re.compile(
    r"^\d+\s+\S.*\b(?:st|street|ave|avenue|rd|road|blvd|dr|drive|hwy|highway|ln|lane|way|pkwy|ct|pl|suite|ste)\b",
    re.IGNORECASE,
)
_CITY_ZIP = re.compile(r"\b[A-Z]{2}\s+\d{5}(?:-\d{4})?\b")  # "Durham NC 27701"
_PHONE = re.compile(r"\(?\d{3}\)?[\s.-]*\d{3}[\s.-]\d{4}")

# Totals block: once we reach it, the items are over.
_STOP_RE = re.compile(r"\b(?:sub\s*-?\s*total|total|tax|balance|amount\s+due)\b", re.IGNORECASE)
# Payment / summary lines that are never items.
_SKIP_RE = re.compile(
    r"\b(?:cash|change|visa|mastercard|amex|discover|debit|credit|card|tip|gratuity|tender|payment|"
    r"auth|approval|savings|saved|coupon|discount)\b",
    re.IGNORECASE,
)
_LEAD_QTY = re.compile(r"^(?P<qty>\d{1,2})\s*[xX@]?\s+(?=\S)")
_AT_QTY = re.compile(r"\b(?P<qty>\d{1,3})\s*[xX@]\s*\$?\d+[.,]\d{2}\b")
_CODE = re.compile(r"(?:^|\s)\d{3,}(?=\s|$)")  # SKU / PLU numbers

# Longest side Tesseract works on. Phone photos are ~4000 px; past ~2000 px OCR just gets slower.
MAX_SIDE = 2000


def preprocess(image_bytes: bytes):
    """Make phone photos friendlier (and faster) for Tesseract."""
    from PIL import Image, ImageOps

    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img)  # phones often store photos sideways + an EXIF flag
    img = ImageOps.grayscale(img)
    if max(img.size) > MAX_SIDE:
        scale = MAX_SIDE / max(img.size)
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    elif img.width < 1000:
        scale = 1000 / img.width
        img = img.resize((1000, int(img.height * scale)), Image.LANCZOS)
    return ImageOps.autocontrast(img)


_WINDOWS_DEFAULTS = [
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
]


def _tesseract_cmd() -> str | None:
    """TESSERACT_CMD from .env, else PATH, else the default Windows install location."""
    configured = get_settings().tesseract_cmd
    if configured:
        return configured
    if shutil.which("tesseract"):
        return None  # pytesseract finds it on PATH
    return next((str(p) for p in _WINDOWS_DEFAULTS if p.is_file()), None)


def tesseract_version() -> str | None:
    import pytesseract

    if cmd := _tesseract_cmd():
        pytesseract.pytesseract.tesseract_cmd = cmd
    try:
        return str(pytesseract.get_tesseract_version())
    except Exception:  # noqa: BLE001
        return None


def extract_text(image_bytes: bytes, psm: int = 6) -> str:
    import pytesseract

    if cmd := _tesseract_cmd():
        pytesseract.pytesseract.tesseract_cmd = cmd
    # --psm 6: one uniform block of text (most receipts); 4: one column of mixed-size text.
    # tessedit_do_invert=0 skips a white-on-black pass receipts never need (faster).
    # thresholding_method=2 (Sauvola) copes with shadows and uneven light in phone photos.
    config = f"--psm {psm} -c tessedit_do_invert=0 -c thresholding_method=2"
    return pytesseract.image_to_string(preprocess(image_bytes), config=config)


def parse_receipt_text(text: str, companies: list[str] | None = None) -> OcrResult:
    """`companies`: partnership names, so a store name close to one is filled in as that name."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    items = _find_line_items(lines)
    return OcrResult(
        vendor=_find_vendor(lines, companies or []),
        purchase_date=_find_date(text),
        total=_find_total(lines, items),
        line_items=items,
        raw_text=text,
    )


def scan_receipt(image_bytes: bytes, companies: list[str] | None = None) -> OcrResult:
    result = parse_receipt_text(extract_text(image_bytes), companies)
    if result.total is None and result.purchase_date is None:
        # Bad read: try once more with a different page layout and keep the better result.
        retry = parse_receipt_text(extract_text(image_bytes, psm=4), companies)
        if _filled(retry) > _filled(result):
            result = retry
    return result


def _filled(r: OcrResult) -> int:
    return sum([r.vendor is not None, r.purchase_date is not None, r.total is not None, bool(r.line_items)])


def _to_amount(raw: str) -> float:
    s = re.sub(r"\s", "", raw).translate(_DIGIT_FIX)
    s = s.replace(",", "") if "." in s else s.replace(",", ".")  # "1,234.56" vs "4,99"
    return float(s)


def _amounts(line: str) -> list[float]:
    return [_to_amount(m) for m in _AMOUNT_RE.findall(line) if any(c.isdigit() for c in m)]


def _last_amount(lines: list[str], regex: re.Pattern) -> float | None:
    for line in reversed(lines):
        if regex.search(line) and (found := _amounts(line)):
            return found[-1]
    return None


def _find_total(lines: list[str], items: list[LineItem]) -> float | None:
    # The last "total" / "amount due" line that isn't a subtotal, savings, item count, etc.
    for line in reversed(lines):
        if _SUBTOTAL_RE.search(line) or _NOT_TOTAL.search(line):
            continue
        if (m := _TOTAL_KW.search(line)) and (found := _amounts(line[m.end() :])):
            return found[-1]
    # No readable total line. Fall back to subtotal + tax...
    subtotal = _last_amount(lines, _SUBTOTAL_RE)
    tax = _last_amount([ln for ln in lines if not _SUBTOTAL_RE.search(ln)], _TAX_RE)
    if subtotal is not None and tax is not None:
        return round(subtotal + tax, 2)
    # ...then the largest amount in the totals block (skipping cash tendered / change)...
    start = next((i for i, ln in enumerate(lines) if _STOP_RE.search(ln)), None)
    if start is not None:
        block = [a for ln in lines[start:] if not _NOT_PAID.search(ln) for a in _amounts(ln)]
        if block:
            return max(block)
    # ...then the items added up.
    if items:
        return round(sum(i.amount or 0 for i in items), 2)
    return None


def _date_from(groups: tuple[str, ...], order: str) -> date | None:
    parts = dict(zip(order, groups))
    try:
        year = int(parts["y"].lstrip("'").translate(_DIGIT_FIX))
        day = int(parts["d"].translate(_DIGIT_FIX))
        month = _MONTHS[parts["M"][:3].lower()] if "M" in parts else int(parts["m"].translate(_DIGIT_FIX))
    except (KeyError, ValueError):
        return None
    if year < 100:
        year += 2000
    if month > 12 >= day:  # day/month order (e.g. 25/10/2026)
        month, day = day, month
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _find_date(text: str, today: date | None = None) -> date | None:
    """The first date on the receipt that could be a purchase date (not in the future, not pre-2000)."""
    latest = (today or date.today()) + timedelta(days=1)  # +1: server vs. phone time zones
    found = []
    for regex, order in _DATE_RES:
        for m in regex.finditer(text):
            if (d := _date_from(m.groups(), order)) and 2000 <= d.year and d <= latest:
                found.append((m.start(), d))
    return min(found)[1] if found else None


def _letters(text: str) -> int:
    return sum(c.isalpha() for c in text)


def _looks_like_vendor(line: str) -> bool:
    chars = line.replace(" ", "")
    return (
        _letters(line) >= 3
        and _letters(line) >= len(chars) / 2  # mostly letters, not OCR noise or numbers
        and not _NOT_VENDOR.search(line)
        and not _ADDRESS.search(line)
        and not _CITY_ZIP.search(line)
        and not _PHONE.search(line)
        and not _amounts(line)
        and not any(r.search(line) for r, _ in _DATE_RES)
    )


def _find_vendor(lines: list[str], companies: list[str]) -> str | None:
    top = [ln for ln in lines[:6] if _looks_like_vendor(ln)]
    # A known partner's name near the top wins, spelled the way the partnership is.
    best, best_score = None, 0.0
    for line in top:
        for company in companies:
            if (s := score(line, company)) > best_score:
                best, best_score = company, s
    if best and best_score >= 0.6:  # same threshold as matching_service.match_partnership
        return best
    if top:
        return top[0]
    return next((ln for ln in lines if _letters(ln) >= 3), None)


def _find_line_items(lines: list[str]) -> list[LineItem]:
    items: list[LineItem] = []
    pending: str | None = None  # a text-only line whose price may be on the next line
    for line in lines:
        if _STOP_RE.search(line):
            if items:
                break
            pending = None
            continue
        if _SKIP_RE.search(line):
            pending = None
            continue
        m = _PRICE_TAIL.search(line)
        if not m or not any(c.isdigit() for c in m["amt"]):
            pending = line if _letters(line) >= 2 else None
            continue
        desc = line[: m.start()].strip()
        if _letters(desc) < 2:
            if desc or not pending:
                pending = None
                continue
            desc = pending  # "Chicken Sandwich" / "45.00" split across two lines
        pending = None
        if m["neg"] or m["neg2"]:
            continue  # discounts / voids
        item = _clean_item(desc, _to_amount(m["amt"]))
        if item:
            items.append(item)
    return items


def _clean_item(desc: str, amount: float) -> LineItem | None:
    qty = None
    if at := _AT_QTY.search(desc):  # "Burger 2 @ 4.99"
        qty = float(at["qty"])
        desc = desc[: at.start()] + desc[at.end() :]
    elif lead := _LEAD_QTY.match(desc):  # "2 Burger" / "2x Burger"
        qty = float(lead["qty"])
        desc = desc[lead.end() :]
    desc = _CODE.sub(" ", desc)
    desc = re.sub(r"\s{2,}", " ", desc).strip(" .:-*#|$")
    if _letters(desc) < 2:
        return None
    return LineItem(description=desc, amount=amount, quantity=qty)
