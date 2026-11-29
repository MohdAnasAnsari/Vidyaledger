"""Reusable input normalisers/validators."""

import re
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, Field

INDIAN_MOBILE_RE = re.compile(r"^[6-9]\d{9}$")


def normalize_indian_mobile(value: object) -> object:
    """'+91 98765-43210' / '098765 43210' -> '9876543210'. Non-strings pass through."""
    if not isinstance(value, str):
        return value
    digits = re.sub(r"\D", "", value)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def _check_mobile(value: str) -> str:
    if not INDIAN_MOBILE_RE.match(value):
        raise ValueError("Enter a valid 10-digit Indian mobile number")
    return value


def _clean_name(value: str) -> str:
    return " ".join(value.split())


IndianMobile = Annotated[
    str, BeforeValidator(normalize_indian_mobile), AfterValidator(_check_mobile)
]
PersonName = Annotated[str, AfterValidator(_clean_name), Field(min_length=2, max_length=120)]
Pin = Annotated[str, Field(pattern=r"^\d{6}$")]
Password = Annotated[str, Field(min_length=8, max_length=128)]
