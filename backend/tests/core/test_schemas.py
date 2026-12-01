"""Why a field was refused, in the language of whoever asked."""

from typing import Annotated

import pytest
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.core.schemas import refusal_sentence
from app.core.translation import Language, in_language


class Form(BaseModel):
    database: str = Field(min_length=1)
    name: str = Field(default="x", min_length=3)
    port: Annotated[int, Field(ge=1)] = 1
    host: str = "h"

    @field_validator("host")
    @classmethod
    def no_spaces(cls, value: str) -> str:
        if " " in value:
            raise ValueError("A host has no spaces")
        return value


def _refusals(language: Language, **values: object) -> dict[str, str]:
    try:
        Form.model_validate(values)
    except ValidationError as exc:
        errors = exc.errors()
        return in_language(language, lambda: {str(e["loc"][0]): refusal_sentence(e) for e in errors})
    pytest.fail("the form was accepted")


def test_an_empty_required_string_reads_as_fill_in() -> None:
    assert _refusals("ru", database="")["database"] == "Заполните это поле"
    assert _refusals("en", database="")["database"] == "Fill in this field"


def test_a_missing_field_reads_as_fill_in() -> None:
    assert _refusals("de")["database"] == "Füllen Sie dieses Feld aus"


def test_the_limit_reaches_the_sentence() -> None:
    refused = _refusals("ru", database="d", name="ab", port=0)
    assert refused["name"] == "Не короче 3 симв."
    assert refused["port"] == "Не меньше 1"


def test_a_validators_own_sentence_loses_pydantics_prefix() -> None:
    assert _refusals("ru", database="d", host="a b")["host"] == "A host has no spaces"
