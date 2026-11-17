"""
Users API — Phase 2 full implementation.

Endpoints:
  POST   /api/users/            Create user
  GET    /api/users/            List all users
  GET    /api/users/{id}        Get user
  PATCH  /api/users/{id}        Update display_name / avatar / settings
  DELETE /api/users/{id}        Delete user (cascades to all characters)
"""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.repositories.user_repo import UserRepository

router = APIRouter(prefix="/api/users", tags=["users"])


def _or_404(obj, label="Resource"):
    if not obj:
        raise HTTPException(status_code=404, detail=f"{label} not found.")
    return obj

def _user_out(u) -> dict:
    return {
        "id": u.id, "username": u.username, "display_name": u.display_name,
        "avatar_path": u.avatar_path, "created_at": u.created_at.isoformat(),
    }


class UserCreate(BaseModel):
    username: str
    display_name: str

class UserUpdate(BaseModel):
    display_name: Optional[str] = None
    avatar_path: Optional[str] = None
    settings_json: Optional[str] = None


@router.post("/", status_code=201)
async def create_user(body: UserCreate, db: Session = Depends(get_db)):
    repo = UserRepository(db)
    try:
        user = repo.create(body.username, body.display_name)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return _user_out(user)


@router.get("/")
async def list_users(db: Session = Depends(get_db)):
    return [_user_out(u) for u in UserRepository(db).list_all()]


@router.get("/{user_id}")
async def get_user(user_id: str, db: Session = Depends(get_db)):
    user = _or_404(UserRepository(db).get(user_id), "User")
    return _user_out(user)


@router.patch("/{user_id}")
async def update_user(user_id: str, body: UserUpdate, db: Session = Depends(get_db)):
    repo = UserRepository(db)
    user = _or_404(repo.get(user_id), "User")
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    user = repo.update(user, **updates)
    return _user_out(user)


@router.delete("/{user_id}", status_code=204)
async def delete_user(user_id: str, db: Session = Depends(get_db)):
    repo = UserRepository(db)
    user = _or_404(repo.get(user_id), "User")
    repo.delete(user)
