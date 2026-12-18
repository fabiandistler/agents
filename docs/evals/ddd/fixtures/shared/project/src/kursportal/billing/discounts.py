"""Department discounts."""

from __future__ import annotations

import sqlite3


def department_discount(connection: sqlite3.Connection, department_id: int, total_cents: int) -> int:
    (yearly_cents,) = connection.execute(
        "SELECT COALESCE(SUM(total_cents), 0) FROM invoices "
        "WHERE department_id = ? AND substr(month, 1, 4) = strftime('%Y', 'now')",
        (department_id,),
    ).fetchone()
    if yearly_cents + total_cents > 5_000_000:
        return total_cents // 20
    return 0
