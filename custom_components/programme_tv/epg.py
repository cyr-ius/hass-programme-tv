"""Programme guide model for the Programme TV integration."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.util import dt as dt_util


@dataclass(frozen=True, slots=True)
class Program:
    """A TV program broadcast on a channel."""

    title: str
    start: datetime
    end: datetime
    subtitle: str | None = None
    category: str | None = None
    description: str | None = None
    season: int | None = None
    episode: int | None = None

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> Program | None:
        """Build a program from the Freebox payload, None if it is unusable."""
        try:
            start = dt_util.utc_from_timestamp(int(raw["date"]))
            end = start + timedelta(seconds=int(raw["duration"]))
            title = str(raw["title"])
        except KeyError, OverflowError, TypeError, ValueError:
            return None
        return cls(
            title=title,
            start=start,
            end=end,
            subtitle=raw.get("sub_title") or None,
            category=raw.get("category_name") or None,
            description=raw.get("desc") or raw.get("short_desc") or None,
            season=raw.get("season_number") or None,
            episode=raw.get("episode_number") or None,
        )

    def is_live(self, now: datetime) -> bool:
        """Return True if the program is being broadcast."""
        return self.start <= now < self.end

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON serializable representation, in local time."""
        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "start": dt_util.as_local(self.start).isoformat(),
            "end": dt_util.as_local(self.end).isoformat(),
            "category": self.category,
            "description": self.description,
            "season": self.season,
            "episode": self.episode,
        }


@dataclass(slots=True)
class Channel:
    """A selected TV channel and its schedule, sorted by start time."""

    id: str
    name: str
    logo_path: str | None = None
    programs: list[Program] = field(default_factory=list)

    def current_program(self, now: datetime) -> Program | None:
        """Return the program being broadcast."""
        return next((prog for prog in self.programs if prog.is_live(now)), None)

    def programs_between(self, start: datetime, end: datetime) -> list[Program]:
        """Return the programs broadcast, even partly, during a period."""
        return [prog for prog in self.programs if prog.start < end and prog.end > start]


def parse_programs(raw_programs: Iterable[dict[str, Any]]) -> list[Program]:
    """Parse, deduplicate and sort programs.

    A program overlapping two time slots is returned in both of them.
    """
    programs = {
        program.start: program
        for raw in raw_programs
        if (program := Program.from_api(raw)) is not None
    }
    return [programs[start] for start in sorted(programs)]
