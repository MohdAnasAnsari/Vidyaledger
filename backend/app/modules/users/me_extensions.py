"""Extra data for GET /me that lives in other modules."""

import uuid

from sqlalchemy.orm import Session

from app.modules.students import service as students_service
from app.modules.users.models import Role
from app.modules.users.schemas import LinkedStudent


def linked_students(session: Session, user_id: uuid.UUID, role: Role) -> list[LinkedStudent]:
    """Children a student login may see (siblings share one login per phone)."""
    if role is not Role.STUDENT:
        return []
    return students_service.linked_students(session, user_id)
