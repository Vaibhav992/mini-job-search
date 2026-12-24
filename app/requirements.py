from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, field_validator

from app import db
from app.skills import ALIASES, find_skills


class Requirements(BaseModel):
    roles: list[str] = Field(min_length=1)
    must_have_skills: list[str] = []
    years_experience: float | None = Field(default=None, ge=0, le=50)
    locations: list[str] = []
    work_mode: Literal["any", "remote_only", "no_remote"] = "any"
    exclude_companies: list[str] = []
    exclude_words: list[str] = []
    max_age_days: int = Field(default=30, ge=1, le=365)
    min_score: int = Field(default=60, ge=0, le=100)
    top_n: int = Field(default=5, ge=1, le=20)

    @field_validator("roles", "must_have_skills", "locations", "exclude_companies", "exclude_words", mode="before")
    @classmethod
    def drop_blanks(cls, values):
        return list(dict.fromkeys(str(value).strip() for value in values if str(value).strip()))

    @field_validator("must_have_skills")
    @classmethod
    def known_skills(cls, values):
        names = set(ALIASES.values()) | {"Go"}
        known = {name.lower(): name for name in names}
        result = []
        for value in values:
            match = known.get(value.lower()) or next(iter(find_skills(value)), None)
            if not match:
                raise ValueError(f"Unknown skill: {value}. Add it to data/skills.txt first.")
            result.append(match)
        return result


def save_requirements(requirements: Requirements):
    db.execute(
        """insert into settings (key, value) values ('requirements', %s)
           on conflict (key) do update set value = excluded.value, updated_at = now()""",
        (Jsonb(requirements.model_dump()),),
    )


def load_requirements() -> Requirements | None:
    saved = db.row("select value from settings where key = 'requirements'")
    return Requirements(**saved["value"]) if saved else None
