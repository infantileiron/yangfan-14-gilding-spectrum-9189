from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, field_validator
from typing import Annotated

from src.business.spectra import BAND_FIELDS
from src.constants.workflow import Decision

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Request):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Import(Request):
    name: Name
    csv: Annotated[str, StringConstraints(min_length=1, max_length=1_000_000)]


class RunRequest(Request):
    dataset_id: Annotated[str, StringConstraints(min_length=36, max_length=36)]
    label: Name
    parameter: FiniteFloat


class ReviewRequest(Request):
    decision: Decision
    samples: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=120)]], Field(max_length=500)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]


class BandReading(Request):
    value: Annotated[FiniteFloat, Field(ge=0.0, le=100.0)]
    sampled_at: datetime


class RemeasureRequest(Request):
    sample_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    readings: Annotated[dict[str, BandReading], Field(min_length=1, max_length=6)]

    @field_validator("readings")
    @classmethod
    def bands_known(cls, readings):
        unknown = sorted(set(readings) - set(BAND_FIELDS))
        if unknown:
            raise ValueError(f"未知波段字段：{', '.join(unknown)}")
        return readings
