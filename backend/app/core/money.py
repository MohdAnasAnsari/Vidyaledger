"""Money is always integer paise (brief §0.6). Display as ₹ with Indian digit grouping."""


def format_inr(paise: int) -> str:
    """12345600 -> '₹1,23,456.00'; -5050 -> '-₹50.50'."""
    sign = "-" if paise < 0 else ""
    rupees, cents = divmod(abs(int(paise)), 100)
    digits = str(rupees)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join([*groups, tail])
    return f"{sign}₹{digits}.{cents:02d}"
