from typing import Annotated

from fastapi import APIRouter, Depends, status

from finanzas.api.deps import CurrentUserDep, UowDep
from finanzas.api.schemas import CategoryCreate, CategoryOut, Problem
from finanzas.application.categories import CategoryService
from finanzas.domain.categories import CategoryKind

router = APIRouter(tags=["categories"])

_problem = {"model": Problem, "content": {"application/problem+json": {}}}


def get_category_service(uow: UowDep) -> CategoryService:
    return CategoryService(uow=uow)


CategoryServiceDep = Annotated[CategoryService, Depends(get_category_service)]


@router.get(
    "/categories",
    summary="Categorías del sistema + propias",
    responses={401: _problem, 422: _problem},
)
def list_categories(
    user: CurrentUserDep, categories: CategoryServiceDep, kind: CategoryKind | None = None
) -> list[CategoryOut]:
    return [CategoryOut.from_category(c) for c in categories.list_categories(user.id, kind)]


@router.post(
    "/categories",
    status_code=status.HTTP_201_CREATED,
    summary="Crear categoría propia (FR-009)",
    responses={401: _problem, 403: _problem, 409: _problem, 422: _problem},
)
def create_category(
    body: CategoryCreate, user: CurrentUserDep, categories: CategoryServiceDep
) -> CategoryOut:
    return CategoryOut.from_category(categories.create(user.id, name=body.name, kind=body.kind))
