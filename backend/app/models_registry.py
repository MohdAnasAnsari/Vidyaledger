"""Import every module's models here so Alembic autogenerate (and tests) see all tables."""

from app.core import audit as _audit  # noqa: F401
from app.modules.academics import models as _academics  # noqa: F401
from app.modules.attendance import models as _attendance  # noqa: F401
from app.modules.fees import models as _fees  # noqa: F401
from app.modules.invoices import models as _invoices  # noqa: F401
from app.modules.jobs import models as _jobs  # noqa: F401
from app.modules.notices import models as _notices  # noqa: F401
from app.modules.notifications import models as _notifications  # noqa: F401
from app.modules.payments import models as _payments  # noqa: F401
from app.modules.payroll import models as _payroll  # noqa: F401
from app.modules.schools import models as _schools  # noqa: F401
from app.modules.students import models as _students  # noqa: F401
from app.modules.upi import models as _upi  # noqa: F401
from app.modules.users import models as _users  # noqa: F401
