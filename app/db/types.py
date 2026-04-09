from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import DateTime, TypeDecorator

UTC = ZoneInfo("UTC")


class TZDateTime(TypeDecorator):
    """DateTime that guarantees UTC-aware values on read.

    SQLite strips timezone offsets when storing DateTime(timezone=True).
    This decorator re-attaches UTC on read so that .astimezone() works
    correctly regardless of the system local timezone.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value
