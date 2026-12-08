"""Change feeds: dates, deadlines and failures. No network."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import respx

from token_doctor.core.cache import get_events, get_next_deadlines, init_db, upsert_events
from token_doctor.core.calendar import events_to_ics
from token_doctor.core.plugin_loader import get_all_plugins
from token_doctor.core.schema import EventType, NormalizedEvent
from token_doctor.platforms.base import find_deadline, parse_feed_entries, safe_fetch_feed

PUBLISHED = datetime(2026, 1, 5, tzinfo=timezone.utc)


def rss(title: str = "v1 will be removed on June 30, 2099", body: str = "") -> bytes:
    return (
        f"<?xml version='1.0'?><rss version='2.0'><channel><item><title>{title}</title>"
        f"<description>{body}</description><link>https://example.com/a</link><guid>a</guid>"
        "<pubDate>Mon, 05 Jan 2026 10:00:00 GMT</pubDate></item></channel></rss>"
    ).encode()


def test_dates_compare_with_an_aware_cutoff() -> None:
    """Used to raise: can't compare offset-naive and offset-aware datetimes."""
    before, after = PUBLISHED - timedelta(days=1), PUBLISHED + timedelta(days=1)
    assert len(parse_feed_entries(rss(), "x", since=before)) == 1
    assert parse_feed_entries(rss(), "x", since=after) == []


@respx.mock
def test_every_plugin_with_a_feed_returns_events() -> None:
    respx.get(url__regex=".*").mock(return_value=httpx.Response(200, content=rss()))
    since = datetime(2025, 1, 1, tzinfo=timezone.utc)
    for name, plugin in get_all_plugins().items():
        events = plugin.collect_changes(since)
        if plugin.metadata["sources_monitored"]:
            assert events, f"{name} monitors a feed but returned nothing"
        assert all(e.platform == name for e in events)


@pytest.mark.parametrize(
    ("text", "kind", "date"),
    [
        ("API v1 will be removed on June 30, 2026.", EventType.SUNSET, (2026, 6, 30)),
        ("Version 3 reaches end of life 2026-09-01", EventType.SUNSET, (2026, 9, 1)),
        ("We sunset v2 on 3rd Feb 2026", EventType.SUNSET, (2026, 2, 3)),
        ("Scheduled maintenance on May 2, 2026", EventType.MAINTENANCE, (2026, 5, 2)),
        ("<p>Retirement date: <b>May 2, 2026</b></p>", EventType.SUNSET, (2026, 5, 2)),
    ],
)
def test_finds_stated_deadlines(text: str, kind: EventType, date: tuple[int, int, int]) -> None:
    assert find_deadline("News", text, PUBLISHED) == (kind, datetime(*date, tzinfo=timezone.utc))


@pytest.mark.parametrize(
    "text",
    [
        "A new feature launches on June 30, 2026",  # nothing ends
        "v1 was sunset on June 30, 2025",  # already past when published
        "v1 will be sunset soon",  # no date
        "v1 is being retired. We launched v2 on June 30, 2026",  # different sentence
        "v1 will be removed on June 31, 2026",  # not a real date
    ],
)
def test_does_not_guess_deadlines(text: str) -> None:
    assert find_deadline("News", text, PUBLISHED) is None


def test_deadline_reaches_the_cache_and_calendar(tmp_path: Path) -> None:
    db = tmp_path / "t.db"
    init_db(db)
    upsert_events(db, parse_feed_entries(rss(), "x"))
    assert [e.title for e in get_next_deadlines(db)] == ["v1 will be removed on June 30, 2099"]
    assert b"20990630" in events_to_ics(get_events(db))


def test_ordinary_posts_stay_out_of_the_calendar() -> None:
    assert b"VEVENT" not in events_to_ics(parse_feed_entries(rss("We redesigned our blog"), "x"))


def test_geolocation_is_not_end_of_life() -> None:
    assert parse_feed_entries(rss("New geolocation API"), "x")[0].event_type != EventType.DEPRECATION


def test_dates_cached_by_older_versions_are_read_as_utc() -> None:
    event = NormalizedEvent(
        platform="x",
        event_type=EventType.SUNSET,
        title="t",
        description="",
        url=None,
        published_at=datetime(2026, 1, 1),
        effective_date=datetime(2026, 2, 1),
        confidence=parse_feed_entries(rss(), "x")[0].confidence,
        source_type="rss",
        raw_id="1",
    )
    assert event.published_at and event.published_at.tzinfo == timezone.utc
    assert event.effective_date and event.effective_date.tzinfo == timezone.utc


@respx.mock
@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(404), "HTTP 404"),
        (httpx.Response(200, text="<html>Not a feed</html>"), "not an RSS or Atom feed"),
    ],
)
def test_broken_feeds_are_reported(
    response: httpx.Response, message: str, caplog: pytest.LogCaptureFixture
) -> None:
    respx.get("https://example.com/feed").mock(return_value=response)
    assert safe_fetch_feed("https://example.com/feed", "x") == []
    assert message in caplog.text
