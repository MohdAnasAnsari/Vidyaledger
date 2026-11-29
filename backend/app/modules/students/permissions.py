"""Who may change which student fields (brief §6)."""

from app.modules.students.models import Student, StudentStatus
from app.modules.users.deps import CurrentUser
from app.modules.users.models import Role

ALL_FIELDS = frozenset(
    {
        "full_name",
        "father_name",
        "student_phone",
        "father_phone",
        "address",
        "dob",
        "roll_no",
        "class_id",
        "join_date",
    }
)
# Teachers may fix spelling and phone numbers of ACTIVE students (every edit is audited).
TEACHER_BASIC_FIELDS = frozenset({"full_name", "father_name", "student_phone", "father_phone"})


def editable_fields(user: CurrentUser, student: Student) -> frozenset[str]:
    if user.role is Role.HEADMASTER:
        return ALL_FIELDS
    if user.role is Role.TEACHER:
        if student.status is StudentStatus.PENDING and student.created_by == user.id:
            return ALL_FIELDS
        if student.status is StudentStatus.ACTIVE:
            return TEACHER_BASIC_FIELDS
    return frozenset()
