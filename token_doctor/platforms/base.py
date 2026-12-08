"""
Base utilities for platform plugins.

- Safe HTTP fetch that catches API/network errors and returns None or empty list.
- Common feed parsing (RSS/Atom) with date handling.
- No token is ever logged or included in errors.
"""

from __future__ import annotations

import logging
import re
from calendar import timegm
from datetime import datetime, timezone
from html import unescape
from time import struct_time
from typing import Any

import feedparser  # type: ignore[import-untyped]

from token_doctor.core.exceptions import APIError, AuthenticationError, NetworkError
from token_doctor.core.http_client import get
from token_doctor.core.schema import (
    ConfidenceLevel,
    EventType,
    NormalizedEvent,
)


def _parse_feed_date(entry: Any) -> datetime | None:
    """Extract published or updated datetime from feed entry."""
    for key in ("published_parsed", "updated_parsed"):
        val = getattr(entry, key, None)
        if val and len(val) >= 6:
            try:
                # feedparser gives UTC struct_time values
                if isinstance(val, struct_time):
                    return datetime.fromtimestamp(timegm(val), tz=timezone.utc)
            except (TypeError, ValueError, OverflowError):
                pass
    return None


logger = logging.getLogger("token_doctor")

_MONTHS = "january february march april may june july august september october november december".split()
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_DATE_RE = re.compile(
    rf"\b(?:(?P<y1>20\d\d)-(?P<m1>\d\d)-(?P<d1>\d\d)"
    rf"|(?P<m2>{_MONTH})\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y2>20\d\d)"
    rf"|(?P<d3>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<m3>{_MONTH}),?\s+(?P<y3>20\d\d))\b",
    re.IGNORECASE,
)
_END_RE = re.compile(
    r"\bsunset|\bend[- ]of[- ](?:life|support)|\beol\b|\bshut(?:ting)?[- ]?down|\bretir(?:e|ed|es|ing|ement)\b"
    r"|\bno longer (?:be )?(?:available|supported|work|function)|\bstops? (?:working|functioning)"
    r"|\b(?:will|to) be (?:removed|disabled|discontinued|turned off)",
    re.IGNORECASE,
)
_MAINTENANCE_RE = re.compile(r"\bmaintenance\b", re.IGNORECASE)
_DEPRECATION_RE = re.compile(r"\bdeprecat|\bsunset|\bend of life\b|\beol\b", re.IGNORECASE)


def _parse_text_date(match: re.Match[str]) -> datetime | None:
    g = match.groupdict()
    try:
        if g["y1"]:
            return datetime(int(g["y1"]), int(g["m1"]), int(g["d1"]), tzinfo=timezone.utc)
        year, name, day = (g["y2"] or g["y3"]), (g["m2"] or g["m3"]), (g["d2"] or g["d3"])
        month = next(i for i, m in enumerate(_MONTHS, 1) if m.startswith(name.lower()[:3]))
        return datetime(int(year), month, int(day), tzinfo=timezone.utc)
    except ValueError:
        return None


def find_deadline(
    title: str, description: str, published: datetime | None
) -> tuple[EventType, datetime] | None:
    """
    Find the date something ends or goes down, as stated in the announcement.

    Only counts a date in the same sentence as a word like "sunset" or "maintenance",
    and only if it is after the publish date. Returns None rather than guess.
    """
    # Block-level tags end a sentence; other tags do not.
    text = re.sub(r"</?(?:p|li|ul|ol|br|div|h\d|tr)\b[^>]*>", "\n", f"{title}\n{description}")
    text = unescape(re.sub(r"<[^>]+>", "", text))
    for sentence in re.split(r"\n+|(?<=[a-z0-9)][.!?])\s+(?=[A-Z])", text):
        if _END_RE.search(sentence):
            kind = EventType.SUNSET
        elif _MAINTENANCE_RE.search(sentence):
            kind = EventType.MAINTENANCE
        else:
            continue
        for match in _DATE_RE.finditer(sentence):
            when = _parse_text_date(match)
            if when and published and when > published:
                return kind, when
    return None


def parse_feed_entries(
    content: bytes | str,
    platform: str,
    source_type: str = "rss",
    confidence: ConfidenceLevel = ConfidenceLevel.MEDIUM,
    since: datetime | None = None,
    event_type_hint: EventType = EventType.ANNOUNCEMENT,
) -> list[NormalizedEvent]:
    """
    Parse RSS/Atom content into NormalizedEvents.
    Filters by `since` if provided.
    """
    events: list[NormalizedEvent] = []
    try:
        fp = feedparser.parse(content)
    except Exception:
        return events
    for entry in getattr(fp, "entries", []):
        title = entry.get("title") or ""
        if not title:
            continue
        link = entry.get("link") or ""
        summary = entry.get("summary") or ""
        published = _parse_feed_date(entry)
        if since and published and published < since:
            continue
        raw_id = (entry.get("id") or link or title)[:200]
        # A stated deadline wins; otherwise infer the type from title keywords
        tl = title.lower()
        deadline = find_deadline(title, summary, published)
        if deadline:
            ev_type = deadline[0]
        elif _DEPRECATION_RE.search(title):
            ev_type = EventType.DEPRECATION
        elif "maintenance" in tl:
            ev_type = EventType.MAINTENANCE
        elif any(k in tl for k in ("version", "release", "upgrade")):
            ev_type = EventType.VERSION_UPGRADE
        else:
            ev_type = event_type_hint
        events.append(
            NormalizedEvent(
                platform=platform,
                event_type=ev_type,
                title=title,
                description=summary,
                url=link or None,
                published_at=published,
                effective_date=deadline[1] if deadline else None,
                confidence=confidence,
                source_type=source_type,
                raw_id=raw_id,
                metadata={},
            )
        )
    return events


def safe_fetch_feed(
    url: str,
    platform: str,
    since: datetime | None = None,
    confidence: ConfidenceLevel = ConfidenceLevel.MEDIUM,
    timeout: float = 25.0,
) -> list[NormalizedEvent]:
    """
    Fetch URL (no auth), parse as RSS/Atom, return normalized events.
    On any network/API error, logs a warning and returns an empty list (no exception).
    """
    try:
        response = get(url, timeout=timeout, raise_for_status=False)
    except (NetworkError, APIError, AuthenticationError) as e:
        logger.warning("%s: could not read feed %s (%s)", platform, url, type(e).__name__)
        return []
    if response.status_code != 200:
        logger.warning("%s: feed %s returned HTTP %s", platform, url, response.status_code)
        return []
    if not feedparser.parse(response.content).version:
        logger.warning("%s: %s is not an RSS or Atom feed", platform, url)
        return []
    return parse_feed_entries(
        response.content,
        platform=platform,
        source_type="rss",
        confidence=confidence,
        since=since,
    )


def safe_get(
    url: str,
    token: str | None = None,
    timeout: float = 25.0,
    raise_for_status: bool = False,
) -> Any:
    """
    GET URL with optional Bearer token.
    If raise_for_status is False, returns response anyway (caller checks .status_code).
    If True, raises token_doctor exceptions on 4xx/5xx.
    """
    return get(
        url,
        token=token,
        timeout=timeout,
        raise_for_status=raise_for_status,
    )
