"""Is everything running?"""

from fastapi import APIRouter

from clipforge import __version__
from clipforge.api.deps import SettingsDep
from clipforge.schemas.system import HealthRead, SystemReport
from clipforge.system.checks import build_report

router = APIRouter(tags=["system"])


@router.get("/health", summary="Is the API running?")
def read_health() -> HealthRead:
    return HealthRead(status="ok", version=__version__)


@router.get("/system", summary="Check every part of the application")
def read_system(settings: SettingsDep, refresh: bool = False) -> SystemReport:
    """Set `refresh` to repeat the encoder test instead of using a recent result."""
    return build_report(settings, refresh=refresh)
