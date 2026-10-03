"""Source-independent vacancy schema."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Vacancy(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, allow_inf_nan=False)

    external_id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    source_url: str = ""
    title: str = Field(min_length=1)
    company: str = "Unknown"
    description: str = ""
    country: str | None = None
    city: str | None = None
    location_raw: str | None = None
    remote_type: str | None = None
    employment_type: str | None = None
    seniority: str | None = None
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    currency: str | None = None
    language: str | None = None
    category: str | None = None
    tags: list[str] = Field(default_factory=list)
    published_at: datetime | None = None
    discovered_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    skills: list[str] = Field(default_factory=list)
    is_ai_related: bool = False

    @field_validator("source")
    @classmethod
    def lowercase_source(cls, value: str) -> str:
        return value.lower()

    @field_validator("published_at", "discovered_at")
    @classmethod
    def utc_dates(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    @field_validator("skills", "tags")
    @classmethod
    def unique_skills(cls, value: list[str]) -> list[str]:
        return sorted({skill.strip() for skill in value if skill.strip()}, key=str.casefold)

    @model_validator(mode="after")
    def salary_order(self) -> "Vacancy":
        if self.salary_min is not None and self.salary_max is not None:
            if self.salary_min > self.salary_max:
                raise ValueError("salary_min must not exceed salary_max")
        return self
