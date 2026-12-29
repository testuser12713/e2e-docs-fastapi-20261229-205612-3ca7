"""Data models of a note and the limits of its fields."""

from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

MAX_TITLE_LENGTH = 100
MAX_CONTENT_LENGTH = 10_000
MAX_TAGS = 5
MAX_TAG_LENGTH = 50
MAX_BODY_BYTES = 262_144

Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TITLE_LENGTH)
]
Content = Annotated[str, StringConstraints(max_length=MAX_CONTENT_LENGTH)]
Tag = Annotated[str, StringConstraints(max_length=MAX_TAG_LENGTH)]


class NoteCreate(BaseModel):
    """What a client sends to create a note."""

    # A note may hold personal data, so validation errors must not quote it.
    model_config = ConfigDict(hide_input_in_errors=True)

    titel: Title
    inhalt: Content = ""
    tags: list[Tag] = Field(default_factory=list, max_length=MAX_TAGS)


class Note(BaseModel):
    """A stored note as the API returns it."""

    model_config = ConfigDict(hide_input_in_errors=True)

    id: int
    titel: str
    inhalt: str
    tags: list[str]
    erstellt_am: AwareDatetime
