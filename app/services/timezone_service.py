import logging

from timezonefinder import TimezoneFinder

log = logging.getLogger(__name__)

_tf = TimezoneFinder()


async def guess_timezone_by_city(city: str) -> str | None:
    """
    Best-effort: geocode city via Nominatim, then timezonefinder.
    Returns TZ name like 'Europe/Moscow' or None.
    """
    city = (city or "").strip()
    if not city:
        return None
    try:
        from geopy.geocoders import Nominatim
    except Exception:
        return None

    try:
        geolocator = Nominatim(user_agent="beauty-booking-bot")
        loc = geolocator.geocode(city, language="ru", timeout=5)
        if not loc:
            return None
        tz = _tf.timezone_at(lat=loc.latitude, lng=loc.longitude)
        return tz
    except Exception:
        log.debug("tz_guess_failed city=%s", city, exc_info=True)
        return None

