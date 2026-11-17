"""
Phase 2 tests — Data Layer (repositories + models).

All tests run against an in-memory SQLite database seeded fresh per test.

Run with:  pytest tests/test_data_layer.py -v
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from app.db.database import Base
import app.models  # noqa – registers all ORM models


# ── Test DB fixture ───────────────────────────────────────────────────────────

@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def set_pragmas(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    Base.metadata.drop_all(engine)


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_user(db, username="john", display_name="John"):
    from app.repositories.user_repo import UserRepository
    return UserRepository(db).create(username, display_name)


def make_character(db, user_id, name="Hero"):
    from app.repositories.character_repo import CharacterRepository
    return CharacterRepository(db).create(user_id, name)


def make_document(db):
    """Insert a minimal Document row directly (no PDF needed)."""
    from app.models.documents import Document
    from app.repositories.base import new_id
    doc = Document(id=new_id(), name="Test Jump", filepath="/tmp/test.pdf", status="parsed")
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


# ── UserRepository ────────────────────────────────────────────────────────────

class TestUserRepository:

    def test_create_user(self, db):
        from app.repositories.user_repo import UserRepository
        repo = UserRepository(db)
        user = repo.create("alice", "Alice")
        assert user.id
        assert user.username == "alice"
        assert user.display_name == "Alice"

    def test_duplicate_username_raises(self, db):
        from app.repositories.user_repo import UserRepository
        repo = UserRepository(db)
        repo.create("alice", "Alice")
        with pytest.raises(ValueError, match="already taken"):
            repo.create("alice", "Alice 2")

    def test_get_by_username(self, db):
        from app.repositories.user_repo import UserRepository
        repo = UserRepository(db)
        repo.create("bob", "Bob")
        found = repo.get_by_username("bob")
        assert found is not None
        assert found.username == "bob"

    def test_get_missing_returns_none(self, db):
        from app.repositories.user_repo import UserRepository
        assert UserRepository(db).get("nonexistent") is None

    def test_update_user(self, db):
        from app.repositories.user_repo import UserRepository
        repo = UserRepository(db)
        user = repo.create("carol", "Carol")
        updated = repo.update(user, display_name="Carol Updated")
        assert updated.display_name == "Carol Updated"

    def test_delete_user(self, db):
        from app.repositories.user_repo import UserRepository
        repo = UserRepository(db)
        user = repo.create("dave", "Dave")
        repo.delete(user)
        assert repo.get(user.id) is None

    def test_list_all(self, db):
        from app.repositories.user_repo import UserRepository
        repo = UserRepository(db)
        repo.create("u1", "User 1")
        repo.create("u2", "User 2")
        assert len(repo.list_all()) == 2


# ── CharacterRepository ───────────────────────────────────────────────────────

class TestCharacterRepository:

    def test_create_character(self, db):
        from app.repositories.character_repo import CharacterRepository
        user = make_user(db)
        char = CharacterRepository(db).create(user.id, "Heroic Soul", "A brave hero")
        assert char.id
        assert char.name == "Heroic Soul"
        assert char.user_id == user.id

    def test_list_for_user(self, db):
        from app.repositories.character_repo import CharacterRepository
        user = make_user(db)
        repo = CharacterRepository(db)
        repo.create(user.id, "Char A")
        repo.create(user.id, "Char B")
        chars = repo.list_for_user(user.id)
        assert len(chars) == 2

    def test_update_character(self, db):
        from app.repositories.character_repo import CharacterRepository
        user = make_user(db)
        repo = CharacterRepository(db)
        char = repo.create(user.id, "Old Name")
        updated = repo.update(char, name="New Name", notes="Updated notes")
        assert updated.name == "New Name"
        assert updated.notes == "Updated notes"

    def test_delete_cascades(self, db):
        from app.repositories.character_repo import CharacterRepository
        from app.models.currencies import Currency
        from app.repositories.base import new_id
        user = make_user(db)
        repo = CharacterRepository(db)
        char = repo.create(user.id, "Doomed")
        # Add a currency wallet
        wallet = Currency(id=new_id(), character_id=char.id, currency_name="CP")
        db.add(wallet)
        db.commit()
        # Delete character
        repo.delete(char)
        # Wallet should be gone too
        assert db.query(Currency).filter(Currency.character_id == char.id).count() == 0

    def test_get_history_empty(self, db):
        from app.repositories.character_repo import CharacterRepository
        user = make_user(db)
        char = CharacterRepository(db).create(user.id, "Fresh")
        history = CharacterRepository(db).get_history(char.id)
        assert history["completed_jumps"] == 0
        assert history["currencies"] == []
        assert history["items"] == []


# ── JumpchainRepository ───────────────────────────────────────────────────────

class TestJumpchainRepository:

    def test_create_jumpchain(self, db):
        from app.repositories.jumpchain_repo import JumpchainRepository
        user = make_user(db)
        char = make_character(db, user.id)
        jc = JumpchainRepository(db).create(char.id, "My Adventure")
        assert jc.id
        assert jc.name == "My Adventure"

    def test_add_jump_sequences_correctly(self, db):
        from app.repositories.jumpchain_repo import JumpchainRepository
        user = make_user(db)
        char = make_character(db, user.id)
        doc  = make_document(db)
        repo = JumpchainRepository(db)
        jc   = repo.create(char.id, "Chain")
        j1 = repo.add_jump(jc.id, doc.id, label="Jump 1")
        j2 = repo.add_jump(jc.id, doc.id, label="Jump 2")
        assert j1.sequence_number == 1
        assert j2.sequence_number == 2

    def test_remove_jump_resequences(self, db):
        from app.repositories.jumpchain_repo import JumpchainRepository
        user = make_user(db)
        char = make_character(db, user.id)
        doc  = make_document(db)
        repo = JumpchainRepository(db)
        jc   = repo.create(char.id, "Chain")
        j1 = repo.add_jump(jc.id, doc.id)
        j2 = repo.add_jump(jc.id, doc.id)
        j3 = repo.add_jump(jc.id, doc.id)
        repo.remove_jump(j2)
        db.refresh(j3)
        assert j3.sequence_number == 2  # was 3, now 2

    def test_reorder_jumps(self, db):
        from app.repositories.jumpchain_repo import JumpchainRepository
        user = make_user(db)
        char = make_character(db, user.id)
        doc  = make_document(db)
        repo = JumpchainRepository(db)
        jc   = repo.create(char.id, "Chain")
        j1 = repo.add_jump(jc.id, doc.id, label="A")
        j2 = repo.add_jump(jc.id, doc.id, label="B")
        j3 = repo.add_jump(jc.id, doc.id, label="C")
        reordered = repo.reorder_jumps(jc.id, [j3.id, j1.id, j2.id])
        seqs = {j.id: j.sequence_number for j in reordered}
        assert seqs[j3.id] == 1
        assert seqs[j1.id] == 2
        assert seqs[j2.id] == 3

    def test_reorder_with_wrong_ids_raises(self, db):
        from app.repositories.jumpchain_repo import JumpchainRepository
        user = make_user(db)
        char = make_character(db, user.id)
        doc  = make_document(db)
        repo = JumpchainRepository(db)
        jc   = repo.create(char.id, "Chain")
        repo.add_jump(jc.id, doc.id)
        with pytest.raises(ValueError):
            repo.reorder_jumps(jc.id, ["totally-wrong-id"])


# ── SessionRepository ─────────────────────────────────────────────────────────

class TestSessionRepository:

    def test_open_session(self, db):
        from app.repositories.session_repo import SessionRepository
        user = make_user(db)
        char = make_character(db, user.id)
        doc  = make_document(db)
        sess = SessionRepository(db).open_session(char.id, doc.id)
        assert sess.id
        assert sess.status == "in_progress"
        assert sess.character_id == char.id

    def test_complete_session(self, db):
        from app.repositories.session_repo import SessionRepository
        user = make_user(db)
        char = make_character(db, user.id)
        doc  = make_document(db)
        repo = SessionRepository(db)
        sess = repo.open_session(char.id, doc.id)
        sess = repo.complete_session(sess)
        assert sess.status == "completed"
        assert sess.completed_at is not None

    def test_add_currency_grant(self, db):
        from app.repositories.session_repo import SessionRepository
        from app.models.currencies import Currency
        user = make_user(db)
        char = make_character(db, user.id)
        doc  = make_document(db)
        repo = SessionRepository(db)
        sess = repo.open_session(char.id, doc.id)
        repo.add_currency_grant(sess, "CP", 500.0, "Bonus Grant")
        wallet = db.query(Currency).filter(
            Currency.character_id == char.id,
            Currency.currency_name == "CP",
        ).first()
        assert wallet is not None
        assert wallet.total_amount >= 500.0  # may include starting budget

    def test_abandon_reverses_currency(self, db):
        from app.repositories.session_repo import SessionRepository
        from app.repositories.selection_repo import SelectionRepository
        from app.models.currencies import Currency
        from app.repositories.base import new_id
        user = make_user(db)
        char = make_character(db, user.id)
        doc  = make_document(db)
        sess_repo = SessionRepository(db)
        sel_repo  = SelectionRepository(db)

        sess = sess_repo.open_session(char.id, doc.id)
        sess_repo.add_currency_grant(sess, "CP", 1000.0, "Budget")

        # Make a selection
        sel_repo.add(sess.id, char.id, "opt_001", cost=100.0, currency="CP")
        wallet_before = db.query(Currency).filter(
            Currency.character_id == char.id, Currency.currency_name == "CP"
        ).first()
        spent_before = wallet_before.spent_amount

        # Reload session with selections
        sess = sess_repo.get_with_selections(sess.id)
        sess_repo.abandon_session(sess)

        db.refresh(wallet_before)
        assert wallet_before.spent_amount < spent_before  # refunded


# ── SelectionRepository ───────────────────────────────────────────────────────

class TestSelectionRepository:

    def _setup(self, db):
        from app.repositories.session_repo import SessionRepository
        user = make_user(db)
        char = make_character(db, user.id)
        doc  = make_document(db)
        repo = SessionRepository(db)
        sess = repo.open_session(char.id, doc.id)
        repo.add_currency_grant(sess, "CP", 1000.0, "Budget")
        return char, sess

    def test_add_selection_debits_wallet(self, db):
        from app.repositories.selection_repo import SelectionRepository
        from app.models.currencies import Currency
        char, sess = self._setup(db)
        sel_repo = SelectionRepository(db)
        sel_repo.add(sess.id, char.id, "perk_001", cost=100.0, currency="CP")
        wallet = db.query(Currency).filter(
            Currency.character_id == char.id, Currency.currency_name == "CP"
        ).first()
        assert wallet.spent_amount == 100.0

    def test_insufficient_funds_raises(self, db):
        from app.repositories.selection_repo import SelectionRepository
        char, sess = self._setup(db)
        sel_repo = SelectionRepository(db)
        with pytest.raises(ValueError, match="Insufficient"):
            sel_repo.add(sess.id, char.id, "perk_expensive", cost=9999.0, currency="CP")

    def test_remove_selection_refunds(self, db):
        from app.repositories.selection_repo import SelectionRepository
        from app.models.currencies import Currency
        char, sess = self._setup(db)
        sel_repo = SelectionRepository(db)
        sel = sel_repo.add(sess.id, char.id, "perk_001", cost=100.0, currency="CP")
        sel_repo.remove(sel, char.id)
        wallet = db.query(Currency).filter(
            Currency.character_id == char.id, Currency.currency_name == "CP"
        ).first()
        assert wallet.spent_amount == 0.0

    def test_quantity_multiplies_cost(self, db):
        from app.repositories.selection_repo import SelectionRepository
        from app.models.currencies import Currency
        char, sess = self._setup(db)
        SelectionRepository(db).add(
            sess.id, char.id, "item_001", cost=50.0, currency="CP", quantity=3
        )
        wallet = db.query(Currency).filter(
            Currency.character_id == char.id, Currency.currency_name == "CP"
        ).first()
        assert wallet.spent_amount == 150.0

    def test_discount_reduces_cost(self, db):
        from app.repositories.selection_repo import SelectionRepository
        from app.models.currencies import Currency
        char, sess = self._setup(db)
        SelectionRepository(db).add(
            sess.id, char.id, "perk_disc", cost=200.0, currency="CP", discount=100.0
        )
        wallet = db.query(Currency).filter(
            Currency.character_id == char.id, Currency.currency_name == "CP"
        ).first()
        assert wallet.spent_amount == 100.0


# ── ItemRepository ────────────────────────────────────────────────────────────

class TestItemRepository:

    def test_add_item(self, db):
        from app.repositories.item_repo import ItemRepository
        user = make_user(db)
        char = make_character(db, user.id)
        item = ItemRepository(db).add(char.id, "Magic Sword", "A gleaming blade")
        assert item.id
        assert item.name == "Magic Sword"
        assert item.quantity == 1

    def test_duplicate_source_option_increments_quantity(self, db):
        from app.repositories.item_repo import ItemRepository
        user = make_user(db)
        char = make_character(db, user.id)
        repo = ItemRepository(db)
        repo.add(char.id, "Potion", source_option_id="opt_potion", quantity=1)
        item = repo.add(char.id, "Potion", source_option_id="opt_potion", quantity=2)
        assert item.quantity == 3

    def test_update_quantity_to_zero_deletes(self, db):
        from app.repositories.item_repo import ItemRepository
        user = make_user(db)
        char = make_character(db, user.id)
        repo = ItemRepository(db)
        item = repo.add(char.id, "Arrow", quantity=5)
        repo.update_quantity(item, 0)
        assert repo.get(item.id) is None

    def test_list_for_character(self, db):
        from app.repositories.item_repo import ItemRepository
        user = make_user(db)
        char = make_character(db, user.id)
        repo = ItemRepository(db)
        repo.add(char.id, "Sword")
        repo.add(char.id, "Shield")
        items = repo.list_for_character(char.id)
        assert len(items) == 2


# ── Currency wallet property ──────────────────────────────────────────────────

class TestCurrencyModel:

    def test_available_property(self, db):
        from app.models.currencies import Currency
        from app.repositories.base import new_id
        user = make_user(db)
        char = make_character(db, user.id)
        wallet = Currency(
            id=new_id(), character_id=char.id,
            currency_name="CP", total_amount=1000.0, spent_amount=350.0
        )
        db.add(wallet)
        db.commit()
        assert wallet.available == 650.0
