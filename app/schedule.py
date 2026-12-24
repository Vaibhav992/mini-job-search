import logging
from datetime import date, datetime, time, timedelta, timezone
from threading import Event, Thread
from typing import Literal
from zoneinfo import ZoneInfo, available_timezones

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, field_validator

from app import db
from app.pipeline import INTERRUPTED, execute, start_run

log = logging.getLogger("uvicorn.error")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
CHECK_EVERY_SECONDS = 20


class Schedule(BaseModel):
    enabled: bool = False
    time: str = Field(default="07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(default=list(DAYS), min_length=1)
    timezone: str = "Asia/Kolkata"

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value):
        if value not in available_timezones():
            raise ValueError(f"Unknown timezone: {value}")
        return value

    def slot_on(self, day: date) -> datetime | None:
        if DAYS[day.weekday()] not in self.days:
            return None
        return datetime.combine(day, time.fromisoformat(self.time), ZoneInfo(self.timezone))

    def next_run(self, now: datetime) -> datetime | None:
        today = now.astimezone(ZoneInfo(self.timezone)).date()
        slots = (self.slot_on(today + timedelta(days=ahead)) for ahead in range(8))
        return next((slot for slot in slots if slot and slot > now), None) if self.enabled else None

    def is_due(self, saved_at: datetime, last_run: datetime | None, now: datetime) -> bool:
        slot = self.slot_on(now.astimezone(ZoneInfo(self.timezone)).date())
        if not self.enabled or slot is None:
            return False
        return saved_at <= slot <= now and (last_run is None or last_run < slot)


class Clock:
    def __init__(self):
        self.stopped = Event()
        self.reload()
        self.last_run = db.row(
            "select max(started_at) as at from runs where trigger = 'schedule' and error is distinct from %s", (INTERRUPTED,)
        )["at"]
        Thread(target=self.watch, name="schedule", daemon=True).start()

    def reload(self):
        saved = db.row("select value, updated_at from settings where key = 'schedule'")
        self.schedule, self.saved_at = (Schedule(**saved["value"]), saved["updated_at"]) if saved else (Schedule(), datetime.now(timezone.utc))

    def save(self, schedule: Schedule):
        db.execute(
            """insert into settings (key, value) values ('schedule', %s)
               on conflict (key) do update set value = excluded.value, updated_at = now()""",
            (Jsonb(schedule.model_dump()),),
        )
        self.reload()

    def watch(self):
        while True:
            now = datetime.now(timezone.utc)
            if self.schedule.is_due(self.saved_at, self.last_run, now):
                self.fire(now)
            if self.stopped.wait(CHECK_EVERY_SECONDS):
                return

    def fire(self, now: datetime):
        try:
            run_id = start_run("schedule")
        except psycopg.OperationalError as error:
            log.warning("Scheduled run is waiting for the database: %s", type(error).__name__)
            return
        except RuntimeError as error:
            log.warning("Scheduled run skipped: %s", error)
            self.last_run = now
            return
        self.last_run = now
        try:
            execute(run_id)
        except Exception:
            log.exception("Scheduled run %s failed", run_id)

    def stop(self):
        self.stopped.set()
