from typing import Literal

from pydantic import BaseModel


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str


class ReadyResponse(BaseModel):
    status: Literal["ready"] = "ready"
    database: Literal["available"] = "available"


class NotReadyResponse(BaseModel):
    status: Literal["not_ready"] = "not_ready"
    database: Literal["unavailable"] = "unavailable"
