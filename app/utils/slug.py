import re

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}$")


def slugify(raw: str) -> str:
    s = raw.strip().lower().replace(" ", "_")
    s = re.sub(r"[^a-z0-9_-]", "", s)
    return s[:62] if s else "master"


def is_valid_slug(slug: str) -> bool:
    return bool(_SLUG_RE.match(slug))
