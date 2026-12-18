"""User settings as an aggregate with value objects and domain events."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Language:
    code: str

    def __post_init__(self) -> None:
        if self.code not in {"de", "en"}:
            raise ValueError("language code must be 'de' or 'en'")


@dataclass(frozen=True)
class PageSize:
    value: int

    def __post_init__(self) -> None:
        if not 10 <= self.value <= 100:
            raise ValueError("page size must be between 10 and 100")


@dataclass(frozen=True)
class SettingsChanged:
    user_id: int
    field_name: str


@dataclass
class UserSettings:
    """Aggregate root for one user's settings."""

    user_id: int
    language: Language
    page_size: PageSize
    email_digest: bool
    version: int = 0
    pending_events: list[SettingsChanged] = field(default_factory=list)

    def change_language(self, language: Language) -> None:
        self.language = language
        self.pending_events.append(SettingsChanged(self.user_id, "language"))

    def change_page_size(self, page_size: PageSize) -> None:
        self.page_size = page_size
        self.pending_events.append(SettingsChanged(self.user_id, "page_size"))

    def toggle_email_digest(self) -> None:
        self.email_digest = not self.email_digest
        self.pending_events.append(SettingsChanged(self.user_id, "email_digest"))
