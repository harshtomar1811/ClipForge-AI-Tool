"""The base class for all tables."""

from enum import StrEnum
from typing import Any, ClassVar

from sqlalchemy import JSON, CheckConstraint, MetaData
from sqlalchemy.orm import DeclarativeBase

# Fixed names for keys and checks. Without them each database invents its own,
# and later migrations could not find the constraint they need to change.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[Any, Any]] = {dict[str, Any]: JSON}


def one_of(column: str, values: type[StrEnum]) -> CheckConstraint:
    """A rule in the database itself: the column holds only these values."""
    allowed = ", ".join(repr(str(value)) for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=f"{column}_valid")
