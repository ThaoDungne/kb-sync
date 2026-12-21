from types import SimpleNamespace

import pytest
from google.genai import types

import uploader
from scraper import Article


def article(id, body="Hi"):
    url = f"https://x.test/{id}"
    return Article(id, f"T{id}", url, f"# T{id}\n\nArticle URL: {url}\n\n{body}\n", f"t{id}.md")


class FakeClient:
    """In-memory stand-in for the parts of genai.Client that the uploader uses."""

    def __init__(self):
        self.stores, self.docs, self.uploads = [], {}, 0
        self.fail_titles = set()
        self.file_search_stores = SimpleNamespace(
            list=lambda: self.stores,
            create=self._create,
            upload_to_file_search_store=self._upload,
            documents=SimpleNamespace(
                list=lambda parent: list(self.docs.values()),
                delete=lambda name, config: self.docs.pop(name),
            ),
        )

    def _create(self, config):
        store = types.FileSearchStore(name="fileSearchStores/1", **config)
        self.stores.append(store)
        return store

    def _upload(self, file_search_store_name, file, config):
        config = types.UploadToFileSearchStoreConfig(**config)  # validates field names
        if config.display_name in self.fail_titles:
            raise RuntimeError("boom")
        self.uploads += 1
        name = f"doc-{self.uploads}"
        self.docs[name] = types.Document(
            name=name,
            state="STATE_ACTIVE",
            display_name=config.display_name,
            custom_metadata=config.custom_metadata,
        )
        return types.UploadToFileSearchStoreOperation(done=True)


@pytest.fixture
def client():
    return FakeClient()


def summary(counts):
    return {k: v for k, v in counts.items() if v and k != "chunks"}


def test_second_run_uploads_nothing(client):
    articles = [article(1), article(2)]
    assert summary(uploader.sync(client, articles)) == {"added": 2}
    assert summary(uploader.sync(client, articles)) == {"skipped": 2}
    assert client.uploads == 2
    assert len(client.stores) == 1


def test_changed_article_replaces_the_old_version(client):
    uploader.sync(client, [article(1), article(2)])
    counts = uploader.sync(client, [article(1, "Changed"), article(2)])
    assert summary(counts) == {"updated": 1, "skipped": 1}
    assert sorted(d.display_name for d in client.docs.values()) == ["T1", "T2"]


def test_deleted_article_is_removed(client):
    uploader.sync(client, [article(1), article(2)])
    assert summary(uploader.sync(client, [article(1)])) == {"skipped": 1, "removed": 1}
    assert len(client.docs) == 1


def test_failed_upload_keeps_old_version_and_is_retried(client):
    uploader.sync(client, [article(1), article(2)])
    client.fail_titles = {"T1"}
    changed = [article(1, "Changed"), article(2)]
    assert summary(uploader.sync(client, changed)) == {"failed": 1, "skipped": 1}
    assert len(client.docs) == 2
    client.fail_titles = set()
    assert summary(uploader.sync(client, changed)) == {"updated": 1, "skipped": 1}


def test_document_that_failed_indexing_is_uploaded_again(client):
    uploader.sync(client, [article(1)])
    client.docs["doc-1"].state = types.DocumentState.STATE_FAILED
    uploader.sync(client, [article(1)])
    assert list(client.docs) == ["doc-2"]


def test_url_is_repeated_under_headings_but_not_in_code():
    text = uploader.prepare_text(article(1, "## A\n\n```\n## not a heading\n```\n\n### B"))
    assert text.count("Article URL: https://x.test/1") == 3
    assert "## not a heading\n```" in text


def test_estimate_chunks():
    assert uploader.estimate_chunks("word " * 10) == 1
    assert uploader.estimate_chunks("word " * 400) == 1
    assert uploader.estimate_chunks("word " * 401) == 2
