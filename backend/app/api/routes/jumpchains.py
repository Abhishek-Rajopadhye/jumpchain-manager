"""
Jumpchains API — Phase 2 full implementation.

Endpoints:
  POST   /api/jumpchains/                           Create jumpchain
  GET    /api/jumpchains/?character_id=             List for character
  GET    /api/jumpchains/{id}                       Detail with ordered jumps
  PATCH  /api/jumpchains/{id}                       Update name/description
  DELETE /api/jumpchains/{id}                       Delete jumpchain
  POST   /api/jumpchains/{id}/jumps                 Add a jump (document)
  DELETE /api/jumpchains/{id}/jumps/{jump_id}       Remove a jump
  PUT    /api/jumpchains/{id}/jumps/reorder         Reorder jumps
"""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.repositories.jumpchain_repo import JumpchainRepository

router = APIRouter(prefix="/api/jumpchains", tags=["jumpchains"])


def _or_404(obj, label="Resource"):
    if not obj:
        raise HTTPException(status_code=404, detail=f"{label} not found.")
    return obj

def _jump_out(j) -> dict:
    return {
        "id": j.id, "jumpchain_id": j.jumpchain_id, "doc_id": j.doc_id,
        "sequence_number": j.sequence_number,
        "label": j.label, "notes": j.notes,
    }

def _jc_out(jc, include_jumps=False) -> dict:
    d = {
        "id": jc.id, "character_id": jc.character_id,
        "name": jc.name, "description": jc.description,
        "created_at": jc.created_at.isoformat(),
    }
    if include_jumps:
        d["jumps"] = [_jump_out(j) for j in sorted(jc.jumps, key=lambda x: x.sequence_number)]
    return d


class JumpchainCreate(BaseModel):
    character_id: str
    name: str
    description: str = ""

class JumpchainUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None

class AddJumpBody(BaseModel):
    doc_id: str
    label: str = ""
    notes: str = ""

class ReorderBody(BaseModel):
    ordered_jump_ids: list[str]


@router.post("/", status_code=201)
async def create_jumpchain(body: JumpchainCreate, db: Session = Depends(get_db)):
    repo = JumpchainRepository(db)
    jc = repo.create(body.character_id, body.name, body.description)
    return _jc_out(jc)


@router.get("/")
async def list_jumpchains(character_id: Optional[str] = None, db: Session = Depends(get_db)):
    repo = JumpchainRepository(db)
    chains = repo.list_for_character(character_id) if character_id else repo.list_all()
    return [_jc_out(jc) for jc in chains]


@router.get("/{jumpchain_id}")
async def get_jumpchain(jumpchain_id: str, db: Session = Depends(get_db)):
    repo = JumpchainRepository(db)
    jc = _or_404(repo.get_with_jumps(jumpchain_id), "Jumpchain")
    return _jc_out(jc, include_jumps=True)


@router.patch("/{jumpchain_id}")
async def update_jumpchain(jumpchain_id: str, body: JumpchainUpdate, db: Session = Depends(get_db)):
    repo = JumpchainRepository(db)
    jc = _or_404(repo.get(jumpchain_id), "Jumpchain")
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    jc = repo.update(jc, **updates)
    return _jc_out(jc)


@router.delete("/{jumpchain_id}", status_code=204)
async def delete_jumpchain(jumpchain_id: str, db: Session = Depends(get_db)):
    repo = JumpchainRepository(db)
    jc = _or_404(repo.get(jumpchain_id), "Jumpchain")
    repo.delete(jc)


@router.post("/{jumpchain_id}/jumps", status_code=201)
async def add_jump(jumpchain_id: str, body: AddJumpBody, db: Session = Depends(get_db)):
    repo = JumpchainRepository(db)
    _or_404(repo.get(jumpchain_id), "Jumpchain")
    try:
        jump = repo.add_jump(jumpchain_id, body.doc_id, body.label, body.notes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _jump_out(jump)


@router.delete("/{jumpchain_id}/jumps/{jump_id}", status_code=204)
async def remove_jump(jumpchain_id: str, jump_id: str, db: Session = Depends(get_db)):
    repo = JumpchainRepository(db)
    jump = _or_404(repo.get_jump(jump_id), "Jump")
    if jump.jumpchain_id != jumpchain_id:
        raise HTTPException(status_code=400, detail="Jump does not belong to this jumpchain.")
    repo.remove_jump(jump)


@router.put("/{jumpchain_id}/jumps/reorder")
async def reorder_jumps(jumpchain_id: str, body: ReorderBody, db: Session = Depends(get_db)):
    repo = JumpchainRepository(db)
    _or_404(repo.get(jumpchain_id), "Jumpchain")
    try:
        jumps = repo.reorder_jumps(jumpchain_id, body.ordered_jump_ids)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return [_jump_out(j) for j in jumps]
