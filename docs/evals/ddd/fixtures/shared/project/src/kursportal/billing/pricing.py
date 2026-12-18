"""Seat prices."""

from __future__ import annotations

import sqlite3


def seat_price(connection: sqlite3.Connection, course_id: int, booked_on, course_start) -> int:
    (list_price,) = connection.execute(
        "SELECT list_price_cents FROM courses WHERE id = ?", (course_id,)
    ).fetchone()
    if (course_start - booked_on).days >= 60:
        return int(list_price * 0.9)
    return list_price
