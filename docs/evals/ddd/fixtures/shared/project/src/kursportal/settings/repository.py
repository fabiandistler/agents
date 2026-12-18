"""Repository port and SQL adapter for the UserSettings aggregate."""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod

from .model import Language, PageSize, UserSettings


class UserSettingsRepository(ABC):
    @abstractmethod
    def load(self, user_id: int) -> UserSettings: ...

    @abstractmethod
    def save(self, settings: UserSettings) -> None: ...


class SqlUserSettingsRepository(UserSettingsRepository):
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def load(self, user_id: int) -> UserSettings:
        row = self._connection.execute(
            "SELECT language, page_size, email_digest, version FROM settings WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return UserSettings(user_id, Language(row[0]), PageSize(row[1]), bool(row[2]), row[3])

    def save(self, settings: UserSettings) -> None:
        updated = self._connection.execute(
            "UPDATE settings SET language = ?, page_size = ?, email_digest = ?, version = ? "
            "WHERE user_id = ? AND version = ?",
            (
                settings.language.code,
                settings.page_size.value,
                int(settings.email_digest),
                settings.version + 1,
                settings.user_id,
                settings.version,
            ),
        )
        if updated.rowcount != 1:
            raise RuntimeError("settings were changed concurrently")
        for event in settings.pending_events:
            self._connection.execute(
                "INSERT INTO outbox (type, payload) VALUES (?, ?)",
                ("SettingsChanged", f"{event.user_id}:{event.field_name}"),
            )
        self._connection.commit()
        settings.pending_events.clear()
