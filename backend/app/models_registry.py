"""Import every module's models here so Alembic autogenerate (and tests) see all tables."""

from app.core import audit as _audit  # noqa: F401
from app.modules.schools import models as _schools  # noqa: F401
from app.modules.users import models as _users  # noqa: F401
