"""Substring search with user input taken literally (no % / _ wildcards smuggled in)."""

ESCAPE = "\\"


def contains_pattern(text: str) -> str:
    r"""'50%_off' -> '%50\%\_off%' for `column.ilike(pattern, escape=ESCAPE)`."""
    literal = (
        text.strip()
        .replace(ESCAPE, ESCAPE * 2)
        .replace("%", ESCAPE + "%")
        .replace("_", ESCAPE + "_")
    )
    return f"%{literal}%"
