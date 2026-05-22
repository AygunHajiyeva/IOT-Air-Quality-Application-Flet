from pydantic import BaseModel, Field, model_validator, constr
from typing import Optional
from datetime import datetime


class RoomCreate(BaseModel):
    room_name: str = Field(..., min_length=1, max_length=100)


class DeviceCreate(BaseModel):
    device_name: constr(strip_whitespace=True, min_length=1, max_length=100)
    room_id: int


class DeviceUpdate(BaseModel):
    device_name: constr(strip_whitespace=True, min_length=1, max_length=100)
    room_id: int


class ThresholdCreate(BaseModel):
    room_id: int
    pollutant_id: int
    min_value: float = Field(..., ge=0)
    max_value: float = Field(..., gt=0)
    alert_level: str = Field(..., pattern="^(warning|danger)$")

    @model_validator(mode="after")
    def max_must_exceed_min(self):
        if self.max_value <= self.min_value:
            raise ValueError("max_value must be greater than min_value")
        return self


class ThresholdUpdate(BaseModel):
    min_value: float = Field(..., ge=0)
    max_value: float = Field(..., gt=0)
    alert_level: str = Field(..., pattern="^(warning|danger)$")

    @model_validator(mode="after")
    def max_must_exceed_min(self):
        if self.max_value <= self.min_value:
            raise ValueError("max_value must be greater than min_value")
        return self


class AlertClear(BaseModel):
    cleared_by: str


class UserRegister(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6)


class UserLogin(BaseModel):
    username: str
    password: str


class SensorReadingOut(BaseModel):
    reading_id: int
    device_id: int
    pollutant_id: int
    value: float
    timestamp: datetime
