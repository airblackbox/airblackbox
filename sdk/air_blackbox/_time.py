"""UTC time in the form records use."""

from datetime import datetime, timezone


def utcnow() -> datetime:
    """The current UTC time without tzinfo.

    ``datetime.utcnow()`` returns the same value but is deprecated. Records
    are written as ``utcnow().isoformat() + "Z"``, so tzinfo stays off.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
