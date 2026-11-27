"""
Characters API — Phase 2 full implementation.

Endpoints:
  POST   /api/characters/                   Create character
  GET    /api/characters/                   List (optionally filtered by user)
  GET    /api/characters/{id}               Character detail
  PATCH  /api/characters/{id}               Update name/description/notes
  DELETE /api/characters/{id}               Delete character
  GET    /api/characters/{id}/overview      Summary, wallets, inventory, jump history with picks
  GET    /api/characters/{id}/history       Aggregated jump history
  GET    /api/characters/{id}/currencies    Currency wallets
  GET    /api/characters/{id}/items         Inventory
"""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session
from app.api.deps import or_404
from app.db.database import get_db
from app.engine.overview import _Docs, character_overview, character_summary
from app.repositories.character_repo import CharacterRepository

router = APIRouter(prefix="/api/characters", tags=["characters"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class CharacterCreate(BaseModel):
    user_id: str
    name: str
    description: str = ""
    notes: str = ""

class CharacterUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    notes: Optional[str] = None
    avatar_path: Optional[str] = None

class CharacterOut(BaseModel):
    id: str
    user_id: str
    name: str
    description: Optional[str]
    avatar_path: Optional[str]
    notes: Optional[str]
    created_at: str

    model_config = ConfigDict(from_attributes=True)


def _char_out(char) -> dict:
    return {
        "id": char.id, "user_id": char.user_id, "name": char.name,
        "description": char.description, "avatar_path": char.avatar_path,
        "notes": char.notes, "created_at": char.created_at.isoformat(),
    }


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("/", status_code=201)
async def create_character(body: CharacterCreate, db: Session = Depends(get_db)):
    repo = CharacterRepository(db)
    try:
        char = repo.create(body.user_id, body.name, body.description, body.notes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _char_out(char)


@router.get("/")
async def list_characters(user_id: Optional[str] = None, db: Session = Depends(get_db)):
    repo = CharacterRepository(db)
    chars = repo.list_for_user(user_id) if user_id else repo.list_all()
    docs = _Docs(db)                       # parsed documents are read once per request, not once per card
    return [{**_char_out(c), "summary": character_summary(db, c.id, docs)} for c in chars]


@router.get("/{character_id}")
async def get_character(character_id: str, db: Session = Depends(get_db)):
    repo = CharacterRepository(db)
    char = or_404(repo.get(character_id), "Character")
    return _char_out(char)


@router.patch("/{character_id}")
async def update_character(character_id: str, body: CharacterUpdate, db: Session = Depends(get_db)):
    repo = CharacterRepository(db)
    char = or_404(repo.get(character_id), "Character")
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    char = repo.update(char, **updates)
    return _char_out(char)


@router.delete("/{character_id}", status_code=204)
async def delete_character(character_id: str, db: Session = Depends(get_db)):
    repo = CharacterRepository(db)
    char = or_404(repo.get(character_id), "Character")
    repo.delete(char)


@router.get("/{character_id}/overview")
async def character_overview_route(character_id: str, db: Session = Depends(get_db)):
    """Everything the character page needs: summary, wallets, inventory and the jump history with picks."""
    char = or_404(CharacterRepository(db).get(character_id), "Character")
    return character_overview(db, char)


@router.get("/{character_id}/history")
async def character_history(character_id: str, db: Session = Depends(get_db)):
    repo = CharacterRepository(db)
    or_404(repo.get(character_id), "Character")
    return repo.get_history(character_id)


@router.get("/{character_id}/currencies")
async def character_currencies(character_id: str, db: Session = Depends(get_db)):
    from app.models.currencies import Currency
    wallets = db.query(Currency).filter(Currency.character_id == character_id).all()
    return [
        {"name": w.currency_name, "total": w.total_amount,
         "spent": w.spent_amount, "available": w.available}
        for w in wallets
    ]


@router.get("/{character_id}/items")
async def character_items(character_id: str, db: Session = Depends(get_db)):
    from app.repositories.item_repo import ItemRepository
    items = ItemRepository(db).list_for_character(character_id)
    return [
        {"id": i.id, "name": i.name, "description": i.description,
         "quantity": i.quantity, "source_doc_id": i.source_doc_id,
         "source_option_id": i.source_option_id,
         "acquired_at": i.acquired_at.isoformat()}
        for i in items
    ]
