"""Shared constraints for local case files and normalized exports."""

from datetime import datetime, timezone
from typing import Annotated
from pydantic import BeforeValidator, Field, StringConstraints, model_validator
from formats import PROFILES, Strict

Key = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=140, pattern=r"^[^\x00-\x1f\x7f]+$"),
]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


def parse_stamp(value):
    if not isinstance(value, str):
        raise ValueError("Use an ISO timestamp with an offset")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Specify an offset")
    return stamp.astimezone(timezone.utc)


Time = Annotated[datetime, BeforeValidator(parse_stamp)]


def distinct(rows, label="ID"):
    values = list(rows)
    if len(set(values)) != len(values):
        raise ValueError(f"Duplicate {label}")


class Scope(Strict):
    case_id: Key
    profile: str = Field(default="generic", max_length=30)

    @model_validator(mode="after")
    def profile_known(self):
        if self.profile not in PROFILES:
            raise ValueError("Unknown SIEM profile")
        return self
