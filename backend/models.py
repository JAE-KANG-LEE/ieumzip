from datetime import date, datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, ConfigDict, model_validator

Domain = Literal["savings","housing"]
class Conditions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capital: int | None = Field(None, ge=0, le=100000000000)
    monthly: int | None = Field(None, ge=0, le=1000000000)
    target: int | None = Field(None, gt=0, le=100000000000)
    move_date: date | None = None
    region: str | None = Field(None, max_length=40)
    alternate: str | None = Field(None, max_length=40)
    budget: int | None = Field(None, ge=0, le=100000000000)
    rent: int | None = Field(None, ge=0, le=100000000)
    area: float | None = Field(None, ge=0, le=1000)
    station_m: int | None = Field(None, ge=0, le=20000)
    branch: bool | None = None
    query_month: str | None = Field(None, pattern=r"^\d{4}(0[1-9]|1[0-2])$")
class Chat(BaseModel):
    session: UUID
    domain: Domain
    message: str = Field(min_length=1,max_length=1500)
    conditions: Conditions = Field(default_factory=Conditions)
class Plan(BaseModel):
    domain: Domain
    title: str = Field(min_length=1,max_length=100)
    start: datetime
    end: datetime
    notes: str = Field("",max_length=10000)
    @model_validator(mode="after")
    def times(self):
        if self.start.tzinfo or self.end.tzinfo or self.end <= self.start:
            raise ValueError("한국 현지 시각으로 종료를 시작 이후로 입력하세요.")
        return self
