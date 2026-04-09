"""Safe parsing helpers for aiogram callback_data."""

from aiogram.types import CallbackQuery


def parse_int(q: CallbackQuery, index: int = 1, sep: str = ":") -> int | None:
    """Extract an integer from callback_data at the given split index.

    Returns None instead of raising on malformed data.
    """
    try:
        return int(q.data.split(sep)[index])
    except (ValueError, IndexError, AttributeError):
        return None
