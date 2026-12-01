"""Run real Tesseract OCR on an image (or a generated sample receipt) and print the parsed result.

    uv run python scripts/ocr_smoke.py                 # generated sample
    uv run python scripts/ocr_smoke.py path/to/receipt.jpg
    uv run python scripts/ocr_smoke.py path/to/folder/     # score a folder of real photos

Folder mode: put receipt photos in a folder (keep real receipts out of git) with an expected.json:
    {"IMG_0001.jpg": {"vendor": "Bull City Burger", "purchase_date": "2026-10-14", "total": 38.41}, ...}
It prints what was read for each photo, how long it took, and how many fields matched.
A vendor counts as matched when it contains the expected name (any case).
"""

import io
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app.services.ocr_service import scan_receipt  # noqa: E402

LINES = [
    "CHICK-FIL-A DURHAM",
    "123 Main St Durham NC",
    "10/14/2026 12:31 PM",
    "",
    "Chicken Sandwich 45.00",
    "Waffle Fries 18.50",
    "Subtotal 63.50",
    "Tax 4.76",
    "TOTAL 68.26",
]


def sample_receipt() -> bytes:
    try:
        font = ImageFont.truetype("arial.ttf", 32)
    except OSError:
        font = ImageFont.load_default(size=32)
    img = Image.new("RGB", (700, 60 + 48 * len(LINES)), "white")
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(LINES):
        draw.text((30, 30 + 48 * i), line, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


FIELDS = ("vendor", "purchase_date", "total")


def _matches(field: str, got, want) -> bool:
    if field == "vendor":
        return bool(got) and str(want).lower() in str(got).lower()
    if field == "total":
        return got is not None and abs(float(got) - float(want)) < 0.01
    return str(got) == str(want)


def score_folder(folder: Path) -> None:
    expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    hits = dict.fromkeys(FIELDS, 0)
    seconds = 0.0
    for name, want in expected.items():
        start = time.perf_counter()
        result = scan_receipt((folder / name).read_bytes())
        took = time.perf_counter() - start
        seconds += took
        marks = []
        for field in FIELDS:
            got = getattr(result, field)
            ok = _matches(field, got, want.get(field))
            hits[field] += ok
            marks.append(f"{field}={got!s:<22}{'ok' if ok else 'MISS'}")
        print(f"{name:<24} {took:4.1f}s  " + "  ".join(marks))
    n = len(expected)
    print(f"\n{n} photos, {seconds / max(n, 1):.1f}s each on average")
    for field in FIELDS:
        print(f"  {field:<14} {hits[field]}/{n}")


if __name__ == "__main__":
    arg = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if arg and arg.is_dir():
        score_folder(arg)
        sys.exit()
    data = arg.read_bytes() if arg else sample_receipt()
    result = scan_receipt(data)
    print(result.model_dump_json(indent=2, exclude={"raw_text"}))
    print("--- raw text ---")
    print(result.raw_text)
