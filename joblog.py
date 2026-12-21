"""Publish the job log to a GitHub Gist so it can be read without a Railway account.

Each run overwrites the same file; the gist's revision history keeps earlier runs.
"""

import logging

import requests

LOG_FILENAME = "last-run.log"

log = logging.getLogger(__name__)


def publish(text: str, gist_id: str, token: str, secrets: list[str]) -> None:
    """Upload the log. A failure is only a warning, as the sync itself is done."""
    for secret in filter(None, [token, *secrets]):
        text = text.replace(secret, "***")
    try:
        response = requests.patch(
            f"https://api.github.com/gists/{gist_id}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
            },
            json={"files": {LOG_FILENAME: {"content": text}}},
            timeout=30,
        )
        response.raise_for_status()
        log.info("Log published to %s", response.json()["html_url"])
    except requests.RequestException as error:
        log.warning("Could not publish the log: %s", error)
