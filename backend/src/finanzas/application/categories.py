"""Category use cases (FR-009): list system + own categories, create own categories."""

from __future__ import annotations

from uuid import UUID

from finanzas.domain.categories import Category, CategoryKind
from finanzas.domain.errors import DuplicateCategoryError
from finanzas.domain.ids import new_id
from finanzas.domain.ports import UnitOfWork


class CategoryService:
    def __init__(self, *, uow: UnitOfWork) -> None:
        self._uow = uow

    def list_categories(
        self, user_id: UUID, kind: str | CategoryKind | None = None
    ) -> list[Category]:
        parsed = CategoryKind.parse(kind) if kind is not None else None
        with self._uow as uow:
            return uow.categories.list_visible(user_id, parsed)

    def create(self, user_id: UUID, *, name: str, kind: str | CategoryKind) -> Category:
        category = Category.create(id=new_id(), user_id=user_id, name=name, kind=kind)
        with self._uow as uow:
            if uow.categories.find_visible_by_name(user_id, category.kind, category.name):
                raise DuplicateCategoryError(field="name")
            uow.categories.add(category)
            uow.commit()
        return category
