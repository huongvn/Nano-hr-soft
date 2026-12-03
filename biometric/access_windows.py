"""
Weekly time windows for access control (specs/004-access-control).

Pure functions, no models: shared by the schedule model, the forms, the
effective-access core and the terminal encoders.

- A week is ``{"0": [[start, end], ...], ..., "6": [...]}``; 0 = Monday.
- A window is ``[start, end)`` in minutes of the day, ``0 <= start < end <= 1440``.
"""

from django.utils.translation import gettext as _

DAYS = tuple(range(7))
MAX_WINDOWS_PER_DAY = 5
DAY_MINUTES = 1440


class WindowError(ValueError):
    def __init__(self, messages):
        self.messages = list(messages)
        super().__init__("; ".join(self.messages))


def day_name(day):
    return [
        _("Monday"),
        _("Tuesday"),
        _("Wednesday"),
        _("Thursday"),
        _("Friday"),
        _("Saturday"),
        _("Sunday"),
    ][int(day)]


def format_minute(minute):
    return f"{minute // 60:02d}:{minute % 60:02d}"


def parse_minute(text):
    """'07:30' -> 450; '24:00' -> 1440. Raises ValueError."""
    hours, _sep, minutes = str(text).strip().partition(":")
    hours, minutes = int(hours), int(minutes or 0)
    if not (0 <= minutes < 60) or not (0 <= hours <= 24):
        raise ValueError(text)
    value = hours * 60 + minutes
    if value > DAY_MINUTES:
        raise ValueError(text)
    return value


def empty_week():
    return {str(day): [] for day in DAYS}


def clean_week(week):
    """
    Validate a schedule's windows (FR-002) and return them sorted.
    Raises WindowError with every problem found.
    """
    if not isinstance(week, dict):
        raise WindowError([_("The time windows are not readable.")])
    errors = []
    cleaned = {}
    for day in DAYS:
        raw = week.get(str(day), week.get(day, [])) or []
        windows = []
        for item in raw:
            try:
                start, end = int(item[0]), int(item[1])
            except (TypeError, ValueError, IndexError):
                errors.append(
                    _("%(day)s: a time window is not readable.")
                    % {"day": day_name(day)}
                )
                continue
            if not (0 <= start < end <= DAY_MINUTES):
                errors.append(
                    _("%(day)s: %(start)s–%(end)s must end after it starts.")
                    % {
                        "day": day_name(day),
                        "start": format_minute(max(start, 0) % (DAY_MINUTES + 1)),
                        "end": format_minute(max(end, 0) % (DAY_MINUTES + 1)),
                    }
                )
                continue
            windows.append([start, end])
        windows.sort()
        if len(windows) > MAX_WINDOWS_PER_DAY:
            errors.append(
                _("%(day)s: at most %(max)s time windows per day.")
                % {"day": day_name(day), "max": MAX_WINDOWS_PER_DAY}
            )
        for before, after in zip(windows, windows[1:]):
            if after[0] < before[1]:
                errors.append(
                    _("%(day)s: %(a)s and %(b)s overlap.")
                    % {
                        "day": day_name(day),
                        "a": "–".join(map(format_minute, before)),
                        "b": "–".join(map(format_minute, after)),
                    }
                )
        cleaned[str(day)] = windows
    if errors:
        raise WindowError(errors)
    return cleaned


def is_never(week):
    return not any(week.get(str(day)) for day in DAYS)


def merge(windows):
    """Union of windows on one day: overlapping or touching ones combine."""
    merged = []
    for start, end in sorted((int(s), int(e)) for s, e in windows):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def union(weeks):
    """Union of several weeks, day by day."""
    combined = {str(day): [] for day in DAYS}
    for week in weeks:
        for day in DAYS:
            combined[str(day)].extend(week.get(str(day), []))
    return {day: merge(windows) for day, windows in combined.items()}


def slots_needed(week):
    """The most windows on any one day: one terminal pattern per slot."""
    return max((len(week.get(str(day), [])) for day in DAYS), default=0)


def slot_patterns(week):
    """
    Split a merged week into slot patterns (research R1): slot i holds the
    i-th window of every day, or None on days with fewer windows. Each slot
    is a tuple of 7 entries, Monday first.
    """
    patterns = []
    for slot in range(slots_needed(week)):
        pattern = []
        for day in DAYS:
            windows = week.get(str(day), [])
            pattern.append(tuple(windows[slot]) if slot < len(windows) else None)
        patterns.append(tuple(pattern))
    return patterns
