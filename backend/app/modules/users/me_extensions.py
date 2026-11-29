"""Extra data for GET /me that lives in other modules (linked students arrive in M2)."""

import uuid

from sqlalchemy.orm import Session

from app.modules.users.models import Role
from app.modules.users.schemas import LinkedStudent


def linked_students(session: Session, user_id: uuid.UUID, role: Role) -> list[LinkedStudent]:
    del session, user_id, role
    return []
