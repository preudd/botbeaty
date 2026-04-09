from dataclasses import dataclass
from math import ceil


@dataclass(frozen=True)
class Page:
    items: list
    page: int
    total_pages: int
    total_items: int
    per_page: int


def paginate(items: list, page: int, per_page: int) -> Page:
    if per_page < 1:
        raise ValueError("per_page must be >= 1")
    total_items = len(items)
    total_pages = max(1, ceil(total_items / per_page))
    page = max(1, min(page, total_pages))
    start = (page - 1) * per_page
    end = start + per_page
    return Page(
        items=items[start:end],
        page=page,
        total_pages=total_pages,
        total_items=total_items,
        per_page=per_page,
    )

