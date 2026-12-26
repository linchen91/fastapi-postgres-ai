from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class DeviceFields(BaseModel):
    Name: Optional[str] = None
    DeviceType: Optional[str] = None
    Params: Optional[str] = None
    Lat: Optional[float] = None
    Lng: Optional[float] = None
    IsActive: Optional[bool] = None
    Status: Optional[str] = None

class DeviceBase(DeviceFields):
    Code: str

class DeviceCreate(DeviceBase):
    pass

class DeviceUpdate(DeviceFields):
    Code: Optional[str] = None

class DeviceOut(DeviceBase):
    Id: int
    CreatedDate: Optional[datetime]
    UpdatedDate: Optional[datetime]

    class Config:
        from_attributes = True
