"""The shape of the system status in the API."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel


class CheckStatus(StrEnum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"


class Fact(BaseModel):
    """One labelled value, such as "Free memory: 9.1 GB"."""

    label: str
    value: str


class SystemCheck(BaseModel):
    id: str
    title: str
    status: CheckStatus
    summary: str
    # What to do about it. Empty when nothing is wrong.
    fix: str = ""
    facts: list[Fact] = []


class SystemReport(BaseModel):
    status: CheckStatus
    version: str
    checked_at: datetime
    checks: list[SystemCheck]


class HealthRead(BaseModel):
    status: str
    version: str
