from datetime import datetime, timezone

from pydantic import BaseModel, Field, field_validator

from .errors import ApiError


def ensure_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ApiError(422, "invalid_time", "时间必须带时区（使用 UTC，例如 2031-01-05T08:00:00Z）")
    return value.astimezone(timezone.utc)


class LoginRequest(BaseModel):
    username: str
    password: str


class BookingCreate(BaseModel):
    instrument_id: int
    start_at: datetime
    end_at: datetime

    @field_validator("start_at", "end_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        return ensure_aware(value)

    @field_validator("end_at")
    @classmethod
    def _order(cls, value: datetime, info) -> datetime:
        start = info.data.get("start_at")
        if start is not None and value <= start:
            raise ApiError(422, "invalid_interval", "结束时间必须晚于开始时间")
        return value


class MaintenanceCreate(BaseModel):
    instrument_id: int
    start_at: datetime
    end_at: datetime
    reason: str | None = None

    @field_validator("start_at", "end_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        return ensure_aware(value)

    @field_validator("end_at")
    @classmethod
    def _order(cls, value: datetime, info) -> datetime:
        start = info.data.get("start_at")
        if start is not None and value <= start:
            raise ApiError(422, "invalid_interval", "结束时间必须晚于开始时间")
        return value


class PriceRules(BaseModel):
    pass
