"""UTC storage and civil-time admission.

Stored instants are timezone-aware UTC. A local civil time is converted only
through from_local, and only after a round trip proves the wall clock exists.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


class ClockError(ValueError):
    """A timestamp cannot be stored under the Stage 2A clock rules."""


class NaiveTimestamp(ClockError):
    """The value has no offset, so it is not an instant."""


class NonexistentLocalTime(ClockError):
    """The civil time falls in a DST gap and is not a real instant."""


class AmbiguousLocalTime(ClockError):
    """The civil time occurs twice and no occurrence was selected."""


def parse_utc(value: datetime | str) -> datetime:
    """Return an aware UTC instant. Reject a naive value."""
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise NaiveTimestamp("naive datetime is rejected")
        return value.astimezone(timezone.utc)
    if not isinstance(value, str):
        raise NaiveTimestamp("timestamp must be an aware datetime or an offset string")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise NaiveTimestamp("timestamp is not an ISO instant with an offset") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise NaiveTimestamp("timestamp lacks an offset")
    return parsed.astimezone(timezone.utc)


def to_civil(instant: datetime, zone: str) -> datetime:
    """Display an already-stored UTC instant in a civil zone. Nothing is stored."""
    utc = parse_utc(instant)
    return utc.astimezone(ZoneInfo(zone))


def from_local(
    wall_time: datetime,
    zone: str,
    *,
    fold: int | None = None,
    offset: timedelta | None = None,
) -> datetime:
    """Convert one real civil time to UTC.

    A DST gap is rejected. A repeated civil hour is rejected unless fold
    or a matching UTC offset selects one occurrence. The returned value is
    timezone-aware UTC.
    """
    if not isinstance(wall_time, datetime) or wall_time.tzinfo is not None:
        raise NaiveTimestamp("civil wall time must be a naive datetime")
    if fold is not None and fold not in (0, 1):
        raise ClockError("fold must be 0 or 1")

    occurrences = _real_occurrences(wall_time, zone)
    if not occurrences:
        raise NonexistentLocalTime(
            f"{wall_time.isoformat(sep=' ')} does not exist in {zone}"
        )
    if fold is None and offset is None:
        if len(occurrences) == 1:
            return occurrences[0][2]
        raise AmbiguousLocalTime(
            f"{wall_time.isoformat(sep=' ')} occurs twice in {zone}"
        )

    chosen = [
        item
        for item in occurrences
        if (fold is None or item[0] == fold) and (offset is None or item[1] == offset)
    ]
    if len(chosen) != 1:
        raise AmbiguousLocalTime(
            f"{wall_time.isoformat(sep=' ')} in {zone} was not resolved to one occurrence"
        )
    return chosen[0][2]


def _real_occurrences(
    wall_time: datetime, zone: str
) -> list[tuple[int, timedelta, datetime]]:
    """Return (fold, offset, utc) for wall times that survive a UTC round trip.

    ZoneInfo accepts a skipped hour and a repeated hour without raising.
    The round trip is the existence check: the civil clock must come back
    unchanged, including its fold.
    """
    civil = ZoneInfo(zone)
    found: list[tuple[int, timedelta, datetime]] = []
    for candidate_fold in (0, 1):
        local = wall_time.replace(tzinfo=civil, fold=candidate_fold)
        utc = local.astimezone(timezone.utc)
        back = utc.astimezone(civil)
        same_wall = back.replace(tzinfo=None) == wall_time
        if same_wall and back.fold == candidate_fold:
            offset = local.utcoffset()
            if offset is None:
                continue
            found.append((candidate_fold, offset, utc))
    return found
