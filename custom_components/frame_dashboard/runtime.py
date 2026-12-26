"""Runtime status for Frame Dashboard."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class DashboardStatus(StrEnum):
    DISABLED = "disabled"
    WAITING_FOR_TV = "waiting_for_tv"
    WAITING_FOR_ART_MODE = "waiting_for_art_mode"
    UPDATING = "updating"
    ACTIVE = "active"
    MANUAL_OVERRIDE = "manual_override"
    RESTORE_PENDING = "restore_pending"
    ERROR = "error"


@dataclass(frozen=True)
class RuntimeStatus:
    status: DashboardStatus = DashboardStatus.DISABLED
    last_update: datetime | None = None
    next_update: datetime | None = None
    next_rotation: datetime | None = None
    last_error: str | None = None
    upload_pending: bool | None = None
