"""
Pinterest plugin: token check via /v5/user_account (Marketing API OAuth).

Declared endpoints and developer changelog.
"""

from __future__ import annotations

from typing import Any

from token_doctor.core.http_client import get
from token_doctor.core.schema import CheckResult, CheckStatus, NormalizedEvent
from token_doctor.platforms.base import safe_fetch_feed

DECLARED_ENDPOINTS = ["https://api.pinterest.com/v5/user_account"]
CHANGELOG_FEEDS: list[str] = []  # No public feed
DOCS_LINKS = [
    "https://developers.pinterest.com/docs/api/v5/",
    "https://developers.pinterest.com/blog",
]

metadata = {
    "platform": "pinterest",
    "auth_types": ["oauth2"],
    "documentation_links": DOCS_LINKS,
    "declared_endpoints": DECLARED_ENDPOINTS,
    "sources_monitored": CHANGELOG_FEEDS,
    "data_collected": ["user_account (username, id) for validation", "developer blog feed"],
}


def token_checks(token: str, config: Any) -> list[CheckResult]:
    """Validate token via Pinterest /v5/user_account (Bearer)."""
    results: list[CheckResult] = []
    endpoint = "https://api.pinterest.com/v5/user_account"
    try:
        resp = get(endpoint, token=token, raise_for_status=False)
        if resp.status_code == 200:
            data = resp.json() if resp.content else {}
            name = data.get("username", data.get("id", "?"))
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
        events.extend(safe_fetch_feed(url, "pinterest", since=since))
    return events


def collect_status() -> None:
    return None


plugin = type(
    "PinterestPlugin",
    (),
    {
        "metadata": metadata,
        "token_checks": lambda self, token, config: token_checks(token, config),
        "collect_changes": lambda self, since: collect_changes(since),
        "collect_status": lambda self: collect_status(),
    },
)()
