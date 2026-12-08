"""Google Ads API plugin: release notes and version lifecycle."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from token_doctor.core.schema import (
    CheckResult,
    CheckStatus,
    ConfidenceLevel,
    NormalizedEvent,
)
from token_doctor.platforms.base import safe_fetch_feed

DECLARED_ENDPOINTS: list[str] = []
# Google Ads API release notes RSS if available; fallback to blog
CHANGELOG_FEEDS = [
    "https://developers.google.com/ads/blog/rss.xml",
]
DOCS_LINKS = [
    "https://developers.google.com/google-ads/api/docs/start",
]

metadata = {
    "platform": "google_ads",
    "auth_types": ["oauth2", "service_account"],
    "documentation_links": DOCS_LINKS,
    "declared_endpoints": DECLARED_ENDPOINTS,
    "sources_monitored": CHANGELOG_FEEDS,
    "data_collected": ["release notes and blog entries; version/sunset keywords"],
}


def token_checks(token: str, config: Any) -> list[CheckResult]:
    """Google Ads does not expose a simple /me; skip or minimal check."""
    results: list[CheckResult] = []
    results.append(
        CheckResult(
            name="validity",
            status=CheckStatus.SKIPPED,
            message="Google Ads token validation not implemented (no simple /me endpoint); use changes fetch only.",
            endpoint_used="",
        )
    )
    return results


def collect_changes(since: datetime | None) -> list[NormalizedEvent]:
    """Fetch Google Ads release notes / blog feeds."""
    events: list[NormalizedEvent] = []
    for url in CHANGELOG_FEEDS:
        events.extend(
            safe_fetch_feed(url, "google_ads", since=since, confidence=ConfidenceLevel.MEDIUM)
        )
    return events


def collect_status() -> list[NormalizedEvent] | None:
    return None


plugin = type(
    "GoogleAdsPlugin",
    (),
    {
        "metadata": metadata,
        "token_checks": lambda self, token, config: token_checks(token, config),
        "collect_changes": lambda self, since: collect_changes(since),
        "collect_status": lambda self: collect_status(),
    },
)()
