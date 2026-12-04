"""Categories (data-model.md › Category). `user_id = None` marks a system category (FR-009)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from finanzas.domain.errors import InvalidCategoryError

NAME_MAX_LENGTH = 40


class CategoryKind(StrEnum):
    INCOME = "income"
    EXPENSE = "expense"

    @classmethod
    def parse(cls, value: str | CategoryKind) -> CategoryKind:
        try:
            return cls(value)
        except ValueError:
            raise InvalidCategoryError("Unknown category kind", field="kind") from None


def normalize_category_name(name: str) -> str:
    normalized = name.strip()
    if not 1 <= len(normalized) <= NAME_MAX_LENGTH:
        raise InvalidCategoryError(
            f"Name must have between 1 and {NAME_MAX_LENGTH} characters", field="name"
        )
    return normalized


@dataclass(frozen=True, slots=True)
class Category:
    id: UUID
    user_id: UUID | None
    name: str
    kind: CategoryKind

    @classmethod
    def create(cls, *, id: UUID, user_id: UUID, name: str, kind: str | CategoryKind) -> Category:
        return cls(
            id=id,
            user_id=user_id,
            name=normalize_category_name(name),
            kind=CategoryKind.parse(kind),
        )

    @property
    def is_system(self) -> bool:
        return self.user_id is None

    def has_name(self, name: str) -> bool:
        """Unique per (user, kind) case-insensitively, system categories included."""
        return self.name.strip().casefold() == name.strip().casefold()
