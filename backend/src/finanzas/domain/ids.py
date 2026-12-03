"""Identifier generation: UUID v7 (time-ordered), see data-model.md."""

from uuid import UUID

from uuid_utils.compat import uuid7


def new_id() -> UUID:
    return uuid7()
