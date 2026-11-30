"""Request and response bodies.

Input models forbid unknown fields, so a typo such as {"listId": 3} is a 422
instead of a silent no-op. Text is trimmed; blank text is rejected.
"""

from typing import Annotated, Self

from fastapi import Path
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models import NAME_MAX, TITLE_MAX

# Ids are 32-bit INTEGER columns. A larger number cannot match a row, and Postgres
# rejects the comparison outright (a 500), so refuse it up front with a 422.
INT32_MAX = 2**31 - 1
Id = Annotated[int, Field(ge=1, le=INT32_MAX)]
IdPath = Annotated[int, Path(ge=1, le=INT32_MAX)]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TITLE_MAX)]
# Target slot among siblings (0 = first). Values past the end mean "last".
Index = Annotated[int, Field(ge=0)]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Patch(_Input):
    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if all(value is None for value in self.model_dump().values()):
            raise ValueError("provide at least one field to change")
        return self


class BoardCreate(_Input):
    name: Name


class BoardUpdate(_Input):
    name: Name


class ListCreate(_Input):
    board_id: Id
    name: Name


class ListUpdate(_Patch):
    name: Name | None = None
    position: Index | None = None


class CardCreate(_Input):
    list_id: Id
    title: Title


class CardUpdate(_Patch):
    title: Title | None = None
    list_id: Id | None = None  # move to another list; without position it goes last
    position: Index | None = None


class _Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CardOut(_Output):
    id: int
    list_id: int
    title: str
    position: int


class ListOut(_Output):
    id: int
    board_id: int
    name: str
    position: int


class ListWithCards(ListOut):
    cards: list[CardOut]


class BoardOut(_Output):
    id: int
    name: str


class BoardDetail(BoardOut):
    lists: list[ListWithCards]
