from uuid import UUID

import pytest

from finanzas.application.categories import CategoryService
from finanzas.domain.categories import CategoryKind
from finanzas.domain.errors import DuplicateCategoryError, InvalidCategoryError
from tests.fakes import FakeUnitOfWork

ANA = UUID("0193a000-0000-7000-8000-000000000001")
BETO = UUID("0193a000-0000-7000-8000-000000000002")


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def service(uow: FakeUnitOfWork) -> CategoryService:
    return CategoryService(uow=uow)


def test_lists_system_categories_by_kind(service: CategoryService) -> None:
    income = service.list_categories(ANA, "income")
    assert [c.name for c in income] == ["Otros", "Salario"]
    assert all(c.is_system for c in income)
    expense = {c.name for c in service.list_categories(ANA, "expense")}
    assert {"Alimentación", "Transporte", "Otros"} <= expense
    assert len(service.list_categories(ANA, None)) == len(income) + len(expense)


def test_own_categories_are_private(service: CategoryService, uow: FakeUnitOfWork) -> None:
    created = service.create(ANA, name=" Mascotas ", kind="expense")
    assert created.name == "Mascotas"
    assert created.user_id == ANA
    assert created.kind is CategoryKind.EXPENSE
    assert uow.commits == 1
    assert "Mascotas" in {c.name for c in service.list_categories(ANA, "expense")}
    assert "Mascotas" not in {c.name for c in service.list_categories(BETO, "expense")}


def test_duplicate_own_name_is_conflict(service: CategoryService) -> None:
    service.create(ANA, name="Mascotas", kind="expense")
    with pytest.raises(DuplicateCategoryError) as exc:
        service.create(ANA, name="MASCOTAS", kind="expense")
    assert exc.value.field == "name"


def test_duplicate_of_system_category_is_conflict(service: CategoryService) -> None:
    with pytest.raises(DuplicateCategoryError):
        service.create(ANA, name="alimentación", kind="expense")


def test_same_name_allowed_for_other_kind_or_user(service: CategoryService) -> None:
    service.create(ANA, name="Mascotas", kind="expense")
    service.create(ANA, name="Mascotas", kind="income")
    service.create(BETO, name="Mascotas", kind="expense")


def test_invalid_name(service: CategoryService) -> None:
    with pytest.raises(InvalidCategoryError):
        service.create(ANA, name="  ", kind="expense")
