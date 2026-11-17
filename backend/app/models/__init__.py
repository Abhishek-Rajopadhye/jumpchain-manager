"""
Import all ORM models here so SQLAlchemy metadata is fully populated
before any create_all() or Alembic autogenerate call.
"""
from app.models.documents import Document, ParsingJob       # noqa: F401
from app.models.users import User                           # noqa: F401
from app.models.characters import Character                 # noqa: F401
from app.models.jumpchains import Jumpchain, JumpchainJump  # noqa: F401
from app.models.sessions import JumpSession                 # noqa: F401
from app.models.selections import Selection                 # noqa: F401
from app.models.currencies import Currency, CurrencyGrant   # noqa: F401
from app.models.items import Item                           # noqa: F401
from app.models.ai import EmbeddingJob, AISession           # noqa: F401
