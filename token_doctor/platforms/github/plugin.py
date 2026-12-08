"""GitHub plugin: token check via /user, API changelog feeds."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from token_doctor.core.http_client import get
from token_doctor.core.schema import (
    CheckResult,
    CheckStatus,
    ConfidenceLevel,
    NormalizedEvent,
)
from token_doctor.platforms.base import safe_fetch_feed

# Declared endpoints and sources (manifest)
DECLARED_ENDPOINTS = ["https://api.github.com/user"]
CHANGELOG_FEEDS = [
    "https://github.blog/changelog/feed/",
]
DOCS_LINKS = [
    "https://docs.github.com/en/rest",
    "https://developer.github.com/changes",
]

metadata = {
    "platform": "github",
    "auth_types": ["oauth", "pat", "app"],
    "documentation_links": DOCS_LINKS,
    "declared_endpoints": DECLARED_ENDPOINTS,
    "sources_monitored": CHANGELOG_FEEDS,
    "data_collected": ["user id, login, scopes (from /user)", "changelog entries from RSS"],
}


def token_checks(token: str, config: Any) -> list[CheckResult]:
    """Validate token via GitHub /user endpoint."""
    results: list[CheckResult] = []
    endpoint = "https://api.github.com/user"
    try:
        resp = get(endpoint, token=token)
        if resp.status_code == 200:
            data = resp.json()
            login = data.get("login", "?")
            results.append(
                CheckResult(
                    name="validity",
                    status=CheckStatus.OK,
                    message=f"Token valid (user: {login})",
                    details={"login": login, "id": data.get("id")},
                    endpoint_used=endpoint,
                )
            )
            # Scopes from header if present
            scopes = resp.headers.get("X-OAuth-Scopes")
            if scopes:
                results.append(
                    CheckResult(
                        name="scopes",
                        status=CheckStatus.OK,
                        message=f"Scopes: {scopes}",
                        details={"scopes": scopes.strip().split(", ") if scopes else []},
                        endpoint_used=endpoint,
                    )
                )
        elif resp.status_code == 401:
            results.append(
                CheckResult(
                    name="validity",
                    status=CheckStatus.ERROR,
                    message="Token invalid or expired",
                    endpoint_used=endpoint,
                )
            )
        elif resp.status_code == 403:
            results.append(
                CheckResult(
                    name="permissions",
                    status=CheckStatus.ERROR,
                    message="Forbidden (rate limit or insufficient scopes)",
                    details={"status_code": 403},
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


def collect_changes(since: datetime | None) -> list[NormalizedEvent]:
    """Fetch GitHub changelog feeds and return normalized events."""
    events: list[NormalizedEvent] = []
    for url in CHANGELOG_FEEDS:
        events.extend(
            safe_fetch_feed(url, "github", since=since, confidence=ConfidenceLevel.HIGH)
        )
    return events


def collect_status() -> list[NormalizedEvent] | None:
    """Optional: GitHub status page events. Not implemented for MVP."""
    return None


plugin = type(
    "GitHubPlugin",
    (),
    {
        "metadata": metadata,
        "token_checks": lambda self, token, config: token_checks(token, config),
        "collect_changes": lambda self, since: collect_changes(since),
        "collect_status": lambda self: collect_status(),
    },
)()
