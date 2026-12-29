"""The exact shapes of data the AI must return, and what the judge sends."""
from typing import Literal

from pydantic import BaseModel, Field


class Fact(BaseModel):
    step: int = Field(ge=1, le=5, description="Which of the 5 steps this fact helps with")
    statement: str = Field(description="The fact in one plain sentence")
    line: int = Field(description="Transcript line number the fact comes from")
    quote: str = Field(description="Exact words copied from that line")


class FactList(BaseModel):
    summary: str = Field(description="Neutral summary of the hearing, 3 sentences at most")
    facts: list[Fact]


class StepAnswer(BaseModel):
    answer: Literal["YES", "NO", "UNCLEAR"]
    reasoning: str = Field(description="Short reasoning using only the given facts and regulations")
    fact_ids: list[str] = Field(description="Ids of the facts used, such as F1")
    regulation_ids: list[str] = Field(description="Ids of the regulation pieces used")
    missing_information: list[str] = Field(description="Evidence that is still needed")


class Upload(BaseModel):
    filename: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1)


class Review(BaseModel):
    reviewer: str = Field(min_length=1, max_length=100)
    decision: Literal["ACCEPTED", "CHANGED", "REJECTED"]
    note: str = Field(min_length=1, max_length=5000)
