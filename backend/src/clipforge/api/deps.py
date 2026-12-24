"""Values that endpoints receive from FastAPI."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from clipforge.core.config import Settings, get_settings
from clipforge.db.session import get_session_factory


def get_session() -> Iterator[Session]:
    """One database session per request. Endpoints commit their own changes."""
    with get_session_factory()() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
