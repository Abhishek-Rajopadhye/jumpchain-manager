from __future__ import annotations
from typing import Optional
from sqlalchemy.orm import Session, joinedload
from app.models.jumpchains import Jumpchain, JumpchainJump
from app.models.documents import Document
from app.repositories.base import BaseRepository, new_id


class JumpchainRepository(BaseRepository[Jumpchain]):
    def __init__(self, db: Session):
        super().__init__(Jumpchain, db)

    def list_for_character(self, character_id: str) -> list[Jumpchain]:
        return (
            self.db.query(Jumpchain)
            .filter(Jumpchain.character_id == character_id)
            .order_by(Jumpchain.created_at.desc())
            .all()
        )

    def get_with_jumps(self, jumpchain_id: str) -> Optional[Jumpchain]:
        return (
            self.db.query(Jumpchain)
            .options(joinedload(Jumpchain.jumps))
            .filter(Jumpchain.id == jumpchain_id)
            .first()
        )

    def create(self, character_id: str, name: str, description: str = "") -> Jumpchain:
        jc = Jumpchain(
            id=new_id(),
            character_id=character_id,
            name=name,
            description=description or None,
        )
        return self.save(jc)

    def update(self, jc: Jumpchain, **fields) -> Jumpchain:
        for k, v in fields.items():
            if k in {"name", "description"}:
                setattr(jc, k, v)
        self.db.commit()
        self.db.refresh(jc)
        return jc

    # ── Jump ordering ─────────────────────────────────────────────────────────

    def add_jump(
        self,
        jumpchain_id: str,
        doc_id: str,
        label: str = "",
        notes: str = "",
    ) -> JumpchainJump:
        """Append a new jump at the end of the sequence."""
        # Validate document exists
        doc = self.db.get(Document, doc_id)
        if not doc:
            raise ValueError(f"Document '{doc_id}' not found.")

        current_max = (
            self.db.query(JumpchainJump)
            .filter(JumpchainJump.jumpchain_id == jumpchain_id)
            .count()
        )
        jump = JumpchainJump(
            id=new_id(),
            jumpchain_id=jumpchain_id,
            doc_id=doc_id,
            sequence_number=current_max + 1,
            label=label or None,
            notes=notes or None,
        )
        self.db.add(jump)
        self.db.commit()
        self.db.refresh(jump)
        return jump

    def remove_jump(self, jump: JumpchainJump) -> None:
        """Remove a jump and re-sequence remaining jumps."""
        jumpchain_id = jump.jumpchain_id
        removed_seq  = jump.sequence_number
        self.db.delete(jump)
        self.db.flush()

        # Compact sequence numbers after the removed entry
        remaining = (
            self.db.query(JumpchainJump)
            .filter(
                JumpchainJump.jumpchain_id == jumpchain_id,
                JumpchainJump.sequence_number > removed_seq,
            )
            .order_by(JumpchainJump.sequence_number)
            .all()
        )
        for j in remaining:
            j.sequence_number -= 1
        self.db.commit()

    def reorder_jumps(self, jumpchain_id: str, ordered_jump_ids: list[str]) -> list[JumpchainJump]:
        """Reorder jumps given a new ordered list of JumpchainJump IDs."""
        jumps = (
            self.db.query(JumpchainJump)
            .filter(JumpchainJump.jumpchain_id == jumpchain_id)
            .all()
        )
        jump_map = {j.id: j for j in jumps}

        if set(ordered_jump_ids) != set(jump_map.keys()):
            raise ValueError("ordered_jump_ids must contain all existing jump IDs, no more, no less.")

        # Phase 1: offset all seqs to large values to avoid transient UNIQUE conflicts
        offset = len(ordered_jump_ids) + 1000
        for j in jumps:
            j.sequence_number = offset + j.sequence_number
        self.db.flush()
        # Phase 2: assign final sequence numbers
        for seq, jid in enumerate(ordered_jump_ids, start=1):
            jump_map[jid].sequence_number = seq
        self.db.commit()
        return sorted(jumps, key=lambda j: j.sequence_number)

    def get_jump(self, jump_id: str) -> Optional[JumpchainJump]:
        return self.db.get(JumpchainJump, jump_id)
