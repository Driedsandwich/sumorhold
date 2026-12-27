"""Bounded, data-only rules for the supported statement layouts."""

from hashlib import sha256
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


HeadingWord = Annotated[str, StringConstraints(min_length=1, max_length=32, pattern=r"^[A-Za-z]+$")]
HeadingWords = Annotated[tuple[HeadingWord, ...], Field(min_length=1, max_length=4)]


class FootnoteRules(BaseModel):
    # No field defaults: Repair sends this schema to the model, and a default would reveal the working values.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    max_size_ratio: Annotated[float, Field(ge=0.3, le=0.9)]
    min_rise_ratio: Annotated[float, Field(ge=0.1, le=0.8)]
    max_rise_ratio: Annotated[float, Field(ge=0.1, le=0.8)]
    max_gap_pt: Annotated[float, Field(ge=0, le=2)]

    @model_validator(mode="after")
    def ordered_rise(self):
        if self.min_rise_ratio > self.max_rise_ratio:
            raise ValueError("Minimum rise must be at most the maximum rise")
        return self


DEFAULT_FOOTNOTE = FootnoteRules(max_size_ratio=0.8, min_rise_ratio=0.2, max_rise_ratio=0.75, max_gap_pt=1.0)


class LayoutRules(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    table_1_headings: HeadingWords = ("Period",)
    table_4_headings: HeadingWords = ("Classification",)
    footnote: FootnoteRules | None = DEFAULT_FOOTNOTE

    def headings(self, number: int) -> HeadingWords:
        return self.table_1_headings if number == 1 else self.table_4_headings

    @property
    def digest(self) -> str:
        return sha256(self.model_dump_json().encode("utf-8")).hexdigest()


DEFAULT_RULES = LayoutRules()


class RulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    base_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    table_1_headings: HeadingWords | None = None
    table_4_headings: HeadingWords | None = None
    footnote: FootnoteRules | None = None

    @model_validator(mode="after")
    def changes_rules(self):
        changed = self.model_fields_set - {"base_sha256"}
        if not changed:
            raise ValueError("A patch must specify at least one change")
        if any(getattr(self, key) is None for key in changed - {"footnote"}):
            raise ValueError("A heading list cannot be null")
        return self

    def apply(self, rules: LayoutRules) -> LayoutRules:
        if self.base_sha256 != rules.digest:
            raise ValueError("Patch base SHA-256 does not match the starting rules")
        changes = self.model_dump(exclude_unset=True, exclude={"base_sha256"})
        return LayoutRules.model_validate({**rules.model_dump(), **changes})
