"""Outside weather and news. Both are optional: if a service fails, saved data keeps working (NFR-11).

Requests contain only the centre of the map area or a public feed address, never citizen data.
"""
import re
from datetime import timedelta, timezone
from urllib.parse import urlsplit

import httpx
from defusedxml import ElementTree
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.tables import NewsReport, User, WeatherReading, now
from app.services import geo, workflow

MAX_BYTES, MAX_ITEMS = 5_000_000, 200
WEATHER_REUSE = timedelta(minutes=10)
WEATHER_VALID = timedelta(hours=6)


class ServiceDown(Exception):
    """An outside service failed or sent something unusable. The message is shown to the user."""


def _get(url: str, limit: int = MAX_BYTES, **params) -> bytes:
    try:
        with httpx.stream("GET", url, params=params or None, timeout=10, follow_redirects=True,
                          headers={"User-Agent": "disaster-response-student-prototype"}) as res:
            res.raise_for_status()
            body = b""
            for part in res.iter_bytes():
                body += part
                if len(body) > limit:
                    raise ServiceDown(f"{urlsplit(url).hostname} sent too much data")
            return body
    except httpx.HTTPStatusError as error:
        why = "has reached its request limit" if error.response.status_code == 429 else \
            f"answered with error {error.response.status_code}"
        raise ServiceDown(f"{urlsplit(url).hostname} {why}. Try again later. Saved data is still in use.") from error
    except httpx.HTTPError as error:
        raise ServiceDown(f"Could not reach {urlsplit(url).hostname}. Saved data is still in use.") from error


def latest_weather(db: Session, max_age: timedelta | None = None) -> WeatherReading | None:
    reading = db.scalar(select(WeatherReading).order_by(WeatherReading.id.desc()).limit(1))
    if not reading:
        return None
    fetched = reading.fetched_at if reading.fetched_at.tzinfo else reading.fetched_at.replace(tzinfo=timezone.utc)
    return None if max_age and now() - fetched > max_age else reading


def refresh_weather(db: Session, user: User) -> WeatherReading:
    """Rain expected in the next 24 hours, from Open-Meteo."""
    if recent := latest_weather(db, WEATHER_REUSE):
        return recent
    body = _get(settings.WEATHER_URL, latitude=round((geo.SOUTH + geo.NORTH) / 2, 2),
                longitude=round((geo.WEST + geo.EAST) / 2, 2), hourly="precipitation", forecast_hours=24)
    try:
        rain = sum(float(v) for v in httpx.Response(200, content=body).json()["hourly"]["precipitation"] if v is not None)
    except (ValueError, KeyError, TypeError) as error:
        raise ServiceDown("The weather service sent an answer this app does not understand") from error
    reading = WeatherReading(rain_24h_mm=round(rain, 1), source=urlsplit(settings.WEATHER_URL).hostname)
    db.add(reading)
    workflow.audit(db, "WEATHER_UPDATED", {"rain_24h_mm": reading.rain_24h_mm, "source": reading.source}, user)
    db.commit()
    return reading


def refresh_news(db: Session, user: User) -> dict:
    """Read each RSS feed, keep items that mention a keyword, and have the news agent check them."""
    seen, added, failed = 0, 0, []
    # Whole words only, so that "India" does not match "Indian Ocean"
    wanted = re.compile(rf"\b({'|'.join(map(re.escape, settings.NEWS_KEYWORDS))})\b", re.IGNORECASE)
    for feed in settings.NEWS_FEEDS:
        host = urlsplit(feed).hostname.removeprefix("www.")
        try:
            items = ElementTree.fromstring(_get(feed)).findall("./channel/item")[:MAX_ITEMS]
        except ServiceDown as error:
            failed.append(str(error))
            continue
        except Exception:  # not XML, or XML with unsafe parts
            failed.append(f"{host} did not send a readable news feed")
            continue
        for item in items:
            seen += 1
            title, detail, link = (" ".join((item.findtext(tag) or "").split()) for tag in ("title", "description", "link"))
            content = f"{title.rstrip('.')}. {detail}"[:2000]
            if not link.startswith(("https://", "http://")) or len(link) > 500 \
                    or not wanted.search(content) \
                    or db.scalar(select(NewsReport.id).where(NewsReport.url == link)):
                continue
            report = NewsReport(source=host[:100], content=content, url=link)
            db.add(report)
            db.flush()
            workflow.check_news(db, report)
            added += 1
    if failed and len(failed) == len(settings.NEWS_FEEDS):
        raise ServiceDown(" ".join(failed))
    workflow.audit(db, "OUTSIDE_NEWS_CHECKED", {"items_read": seen, "added": added, "failed": failed}, user)
    db.commit()
    return {"items_read": seen, "added": added, "keywords": settings.NEWS_KEYWORDS, "failed": failed}
