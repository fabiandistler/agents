"""Application service: the only entry point the web layer calls."""

from __future__ import annotations

from .model import Language, PageSize
from .repository import UserSettingsRepository


class SettingsApplicationService:
    def __init__(self, repository: UserSettingsRepository) -> None:
        self._repository = repository

    def change_language(self, user_id: int, code: str) -> None:
        settings = self._repository.load(user_id)
        settings.change_language(Language(code))
        self._repository.save(settings)

    def change_page_size(self, user_id: int, value: int) -> None:
        settings = self._repository.load(user_id)
        settings.change_page_size(PageSize(value))
        self._repository.save(settings)

    def toggle_email_digest(self, user_id: int) -> None:
        settings = self._repository.load(user_id)
        settings.toggle_email_digest()
        self._repository.save(settings)
