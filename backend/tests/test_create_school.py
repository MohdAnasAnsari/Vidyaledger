"""scripts/create_school.py (PLATFORM_ADMIN onboarding)."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.schools.models import School
from app.modules.users.models import Role, User

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "create_school.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("create_school", SCRIPT)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_creates_school_and_headmaster_who_can_log_in(
    client: TestClient, db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _load()
    code = script.main(
        [
            "--name",
            "Demo Public School",
            "--code",
            "dps",
            "--hm-name",
            "Asha  Verma",
            "--hm-phone",
            "+91 98765 43210",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    password = out.split("must be changed at first login): ")[1].split()[0]

    school = db.scalar(select(School).where(School.code == "DPS"))
    assert school is not None
    hm = db.scalar(select(User).where(User.school_id == school.id))
    assert hm is not None
    assert hm.role is Role.HEADMASTER
    assert hm.full_name == "Asha Verma"
    assert hm.must_change_secret is True

    login = client.post(
        "/api/v1/auth/login", json={"kind": "staff", "phone": "9876543210", "secret": password}
    )
    assert login.status_code == 200
    assert login.json()["user"]["school"]["name"] == "Demo Public School"

    again = script.main(
        [
            "--name",
            "Another School",
            "--code",
            "DPS",
            "--hm-name",
            "A B",
            "--hm-phone",
            "9876543211",
        ]
    )
    assert again == 1
