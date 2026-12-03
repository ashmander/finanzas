"""System categories (spec.md › FR-009). Shared by the initial migration and test fixtures.

IDs are deterministic (UUID v5) so every database gets the same identifiers.
"""

from uuid import UUID, uuid5

_NAMESPACE = UUID("6f1c5b4e-2a7d-4c1e-9b8a-3d2f1e0c9a7b")

SYSTEM_CATEGORIES: list[tuple[str, str]] = [
    ("Alimentación", "expense"),
    ("Transporte", "expense"),
    ("Vivienda", "expense"),
    ("Servicios", "expense"),
    ("Salud", "expense"),
    ("Entretenimiento", "expense"),
    ("Otros", "expense"),
    ("Salario", "income"),
    ("Otros", "income"),
]


def system_category_id(name: str, kind: str) -> UUID:
    return uuid5(_NAMESPACE, f"{kind}:{name}")


def system_category_rows() -> list[dict[str, object]]:
    return [
        {"id": system_category_id(name, kind), "user_id": None, "name": name, "kind": kind}
        for name, kind in SYSTEM_CATEGORIES
    ]
