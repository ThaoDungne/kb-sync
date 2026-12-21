import pytest
import requests

import joblog
import main


@pytest.fixture
def published(monkeypatch):
    """Configure the job and capture what would be sent to GitHub."""
    sent = {}

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"html_url": "https://gist.test/1"}

    def patch(url, json, **kwargs):
        sent["url"] = url
        sent["text"] = json["files"][joblog.LOG_FILENAME]["content"]
        return Response()

    monkeypatch.setattr(requests, "patch", patch)
    monkeypatch.setattr(main, "load_dotenv", lambda: None)
    monkeypatch.setenv("API_KEY", "secret-key")
    monkeypatch.setenv("GIST_ID", "abc")
    monkeypatch.setenv("GITHUB_TOKEN", "secret-token")
    return sent


def test_crash_is_published_without_secrets_and_exits_1(published, monkeypatch):
    def crash(api_key):
        raise RuntimeError(f"bad key {api_key}")

    monkeypatch.setattr(main, "run", crash)
    assert main.main() == 1
    assert published["url"].endswith("/gists/abc")
    assert "RuntimeError: bad key ***" in published["text"]
    assert "secret" not in published["text"]


def test_publish_failure_does_not_fail_the_job(published, monkeypatch):
    def offline(*args, **kwargs):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(requests, "patch", offline)
    monkeypatch.setattr(main, "run", lambda api_key: 0)
    assert main.main() == 0


def test_gist_is_optional(published, monkeypatch):
    monkeypatch.delenv("GIST_ID")
    monkeypatch.setattr(main, "run", lambda api_key: 0)
    assert main.main() == 0
    assert published == {}


def test_missing_api_key_exits_1(published, monkeypatch):
    monkeypatch.delenv("API_KEY")
    assert main.main() == 1
