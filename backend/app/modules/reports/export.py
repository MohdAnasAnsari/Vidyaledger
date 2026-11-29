"""CSV files that open cleanly in Excel / Google Sheets, Hindi names included."""

import csv
import io
import re
from collections.abc import Iterable
from datetime import date

from fastapi import Response

# A cell starting with one of these is run as a formula by spreadsheet apps (CSV injection).
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


def cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, int | float):
        return str(value)
    text = value.isoformat() if isinstance(value, date) else str(value)
    if text.startswith(_FORMULA_START) and not _NUMBER.match(text):
        return f"'{text}"
    return text


def rupees(paise: int) -> str:
    """Plain number for spreadsheets: 123456 -> '1234.56' (no ₹, no grouping)."""
    sign = "-" if paise < 0 else ""
    whole, cents = divmod(abs(paise), 100)
    return f"{sign}{whole}.{cents:02d}"


def csv_response(filename: str, header: list[str], rows: Iterable[Iterable[object]]) -> Response:
    buffer = io.StringIO()
    buffer.write("﻿")  # BOM: Excel then reads the file as UTF-8 (Devanagari names)
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([cell(v) for v in row])
    return Response(
        content=buffer.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
