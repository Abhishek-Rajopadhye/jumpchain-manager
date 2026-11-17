from __future__ import annotations
from typing import Optional
from sqlalchemy.orm import Session
from app.models.users import User
from app.repositories.base import BaseRepository, new_id


class UserRepository(BaseRepository[User]):
    def __init__(self, db: Session):
        super().__init__(User, db)

    def get_by_username(self, username: str) -> Optional[User]:
        return self.db.query(User).filter(User.username == username).first()

    def create(self, username: str, display_name: str) -> User:
        if self.get_by_username(username):
            raise ValueError(f"Username '{username}' is already taken.")
        user = User(id=new_id(), username=username, display_name=display_name)
        return self.save(user)

    def update(self, user: User, **fields) -> User:
        allowed = {"display_name", "avatar_path", "settings_json"}
        for k, v in fields.items():
            if k in allowed:
                setattr(user, k, v)
        self.db.commit()
        self.db.refresh(user)
        return user
