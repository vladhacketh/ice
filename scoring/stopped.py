"""Paper rules that no longer open a new bet.

The 15 December 2026 verdict writes the names. A rule in this set does
not get a new row. A bet that is already on the log still settles.
Nothing is deleted.
"""

# Filled by the verdict. Empty until that run says a rule lost money.
STOPPED = frozenset({'Period 1 total at the start', 'Period winner after a goal P1-2 at detection', 'Period winner after a goal in periods 1-2', 'Third-period winner after a goal', 'kalshi fade', 'period total', 'period winner', 'power play'})


def opens(name: str) -> bool:
    """True when this strategy may still open a paper bet."""
    return name not in STOPPED


def keep(row) -> bool:
    """True when this row may be appended. A row with no strategy is kept."""
    if not isinstance(row, dict):
        return True
    name = row.get("strategy") or ""
    if not name:
        return True
    return opens(name)
