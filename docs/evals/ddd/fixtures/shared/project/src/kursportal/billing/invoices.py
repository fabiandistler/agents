"""Monthly department invoices."""

from __future__ import annotations

import sqlite3

from .discounts import department_discount
from .pricing import seat_price


def invoice_department(connection: sqlite3.Connection, department_id: int, month: str) -> int:
    rows = connection.execute(
        "SELECT course_id, seats, booked_on, cancelled_on, course_start FROM bookings "
        "WHERE department_id = ? AND month = ?",
        (department_id, month),
    ).fetchall()
    total_cents = 0
    for course_id, seats, booked_on, cancelled_on, course_start in rows:
        price = seat_price(connection, course_id, booked_on, course_start)
        if cancelled_on is not None:
            days_before = (course_start - cancelled_on).days
            if days_before >= 14:
                continue
            price = price // 2 if days_before >= 3 else price
        total_cents += price * seats
    total_cents -= department_discount(connection, department_id, total_cents)
    connection.execute(
        "INSERT INTO invoices (department_id, month, total_cents) VALUES (?, ?, ?)",
        (department_id, month, total_cents),
    )
    connection.commit()
    return total_cents


def correct_invoice(connection: sqlite3.Connection, invoice_id: int, total_cents: int) -> None:
    if total_cents < 0:
        total_cents = 0
    connection.execute(
        "UPDATE invoices SET total_cents = ? WHERE id = ?", (total_cents, invoice_id)
    )
    connection.commit()
