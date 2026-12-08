"""
Reddit plugin: token check via /api/v1/me (OAuth).

Uses oauth.reddit.com; token is OAuth access token.
"""

from __future__ import annotations

from typing import Any

from token_doctor.core.http_client import get
from token_doctor.core.schema import CheckResult, CheckStatus, NormalizedEvent
from token_doctor.platforms.base import safe_fetch_feed

DECLARED_ENDPOINTS = ["https://oauth.reddit.com/api/v1/me"]
CHANGELOG_FEEDS: list[str] = []  # No public feed
DOCS_LINKS = ["https://www.reddit.com/dev/api/", "https://github.com/reddit-archive/reddit/wiki"]

metadata = {
    "platform": "reddit",
    "auth_types": ["oauth2", "script", "installed"],
    "documentation_links": DOCS_LINKS,
    "declared_endpoints": DECLARED_ENDPOINTS,
    "sources_monitored": CHANGELOG_FEEDS,
    "data_collected": ["username, id from /me", "redditdev subreddit feed"],
}


def token_checks(token: str, config: Any) -> list[CheckResult]:
    """Validate token via Reddit OAuth /api/v1/me (Bearer)."""
    results: list[CheckResult] = []
    endpoint = "https://oauth.reddit.com/api/v1/me"
    try:
        resp = get(
            endpoint,
            token=token,
            headers={"User-Agent": "token-doctor/0.1.0"},
            raise_for_status=False,
        )
        if resp.status_code == 200:
            data = resp.json() if resp.content else {}
            name = data.get("name", "?")
            results.append(
                CheckResult(
                    name="validity",
                    status=CheckStatus.OK,
                    message=f"Token valid (user: {name})",
                    details={"id": data.get("id")},
                    endpoint_used=endpoint,
                )
            )
        elif resp.status_code in (401, 403):
            results.append(
                CheckResult(
                    name="validity",
                    status=CheckStatus.ERROR,
                    message="Token invalid or expired",
                    endpoint_used=endpoint,
                )
            )
        else:
            results.append(
                CheckResult(
                    name="validity",
                    status=CheckStatus.WARNING,
                    message=f"Unexpected status {resp.status_code}",
                    details={"status_code": resp.status_code},
                    endpoint_used=endpoint,
                )
            )
    except Exception as e:
        results.append(
            CheckResult(
                name="validity",
                status=CheckStatus.ERROR,
                message=str(e)[:200],
                endpoint_used=endpoint,
            )
        )
    return results


def collect_changes(since: Any) -> list[NormalizedEvent]:
    events: list[NormalizedEvent] = []
    for url in CHANGELOG_FEEDS:
        events.extend(safe_fetch_feed(url, "reddit", since=since))
    return events


def collect_status() -> None:
    return None


plugin = type(
    "RedditPlugin",
    (),
    {
        "metadata": metadata,
        "token_checks": lambda self, token, config: token_checks(token, config),
        "collect_changes": lambda self, since: collect_changes(since),
        "collect_status": lambda self: collect_status(),
    },
)()
