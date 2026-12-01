from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from supabase import Client

from app.db.repositories import ReceiptImageStore, ReceiptRepo
from app.deps import get_current_user, get_supabase
from app.schemas.receipt import OcrResult, Receipt, ReceiptBase, ReceiptCreate
from app.services.validation_service import find_flags

router = APIRouter(prefix="/receipts", tags=["receipts"])


class ValidateRequest(BaseModel):
    receipt: ReceiptCreate
    ocr: OcrResult | None = None


@router.get("", response_model=list[Receipt])
def list_receipts(
    partnership_id: str | None = None,
    db: Client = Depends(get_supabase),
    _user=Depends(get_current_user),
):
    return ReceiptRepo(db).list(partnership_id)


@router.post("/validate", response_model=list[str])
def validate_receipt(body: ValidateRequest, db: Client = Depends(get_supabase), _user=Depends(get_current_user)):
    """Return duplicate/mismatch flags to show the user before they confirm."""
    existing = ReceiptRepo(db).same_day_same_vendor(body.receipt.vendor, body.receipt.purchase_date.isoformat())
    return find_flags(body.receipt, existing, body.ocr)


def get_receipt_repo(db: Client = Depends(get_supabase)) -> ReceiptRepo:
    return ReceiptRepo(db)


def get_image_store(db: Client = Depends(get_supabase)) -> ReceiptImageStore:
    return ReceiptImageStore(db)


@router.get("/{receipt_id}/image-url")
def receipt_image(
    receipt_id: UUID,
    repo: ReceiptRepo = Depends(get_receipt_repo),
    store: ReceiptImageStore = Depends(get_image_store),
    _user=Depends(get_current_user),
):
    """A 5-minute link to the photo the OCR step stored. JSON (not a redirect) so it works with sign-in."""
    receipt = repo.get(str(receipt_id))
    if not receipt:
        raise HTTPException(404, "Receipt not found")
    if not receipt.get("image_path"):
        raise HTTPException(404, "This receipt has no photo")
    url = store.signed_url(receipt["image_path"])
    if not url:
        raise HTTPException(404, "Photo is missing from storage")
    return {"url": url}


@router.post("", response_model=Receipt, status_code=201)
def create_receipt(body: ReceiptCreate, db: Client = Depends(get_supabase), user=Depends(get_current_user)):
    data = body.model_dump(mode="json")
    data["logged_by"] = user.id
    return ReceiptRepo(db).create(data)


@router.get("/{receipt_id}", response_model=Receipt)
def get_receipt(receipt_id: UUID, repo: ReceiptRepo = Depends(get_receipt_repo), _user=Depends(get_current_user)):
    receipt = repo.get(str(receipt_id))
    if not receipt:
        raise HTTPException(404, "Receipt not found")
    return receipt


@router.put("/{receipt_id}", response_model=Receipt)
def update_receipt(
    receipt_id: UUID,
    body: ReceiptBase,
    repo: ReceiptRepo = Depends(get_receipt_repo),
    _user=Depends(get_current_user),
):
    """Correct a saved receipt. The photo and who logged it stay as they were."""
    # TODO: restrict to staff role once roles are wired up (the database policy already does).
    receipt = repo.update(str(receipt_id), body.model_dump(mode="json"))
    if not receipt:
        raise HTTPException(404, "Receipt not found")
    return receipt
