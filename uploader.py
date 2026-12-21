"""Sync Markdown articles to a Gemini File Search store, uploading only the delta.

Each document stores its article id and content hash as metadata, so the store
itself records what was uploaded and the job needs no local state between runs.
"""

import hashlib
import io
import logging
import math
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from google import genai
from google.genai import types

from scraper import Article

STORE_NAME = "kb-sync"
MAX_TOKENS_PER_CHUNK = 400
OVERLAP_TOKENS = 40
WORKERS = 8
UPLOAD_TIMEOUT = 300  # seconds
POLL_INTERVAL = 2  # seconds

log = logging.getLogger(__name__)


def make_client(api_key: str) -> genai.Client:
    retry = types.HttpRetryOptions(attempts=5)
    return genai.Client(
        api_key=api_key, http_options=types.HttpOptions(retry_options=retry)
    )


def sync(client: genai.Client, articles: list[Article]) -> Counter:
    """Make the store match `articles` and return the counts of what happened."""
    store = _get_or_create_store(client)
    existing = _documents_by_article(client, store)

    with ThreadPoolExecutor(WORKERS) as pool:
        results = pool.map(
            lambda a: _sync_article(client, store, a, existing.get(str(a.id), [])),
            articles,
        )
        counts = Counter(added=0, updated=0, skipped=0, removed=0, failed=0, chunks=0)
        for status, chunks in results:
            counts[status] += 1
            counts["chunks"] += chunks

    # Articles deleted from the help center must not be answered from any more.
    for article_id in existing.keys() - {str(a.id) for a in articles}:
        _delete(client, existing[article_id])
        counts["removed"] += 1
    return counts


def _sync_article(
    client: genai.Client, store: str, article: Article, documents: list[types.Document]
) -> tuple[str, int]:
    """Return (status, estimated number of chunks uploaded)."""
    text = prepare_text(article)
    digest = content_hash(text)
    current = [
        d
        for d in documents
        if _metadata(d).get("hash") == digest and d.state != types.DocumentState.STATE_FAILED
    ]
    try:
        if not current:
            _upload(client, store, article, text, digest)
        # Old versions go only after the new one is in, so there is never a gap.
        keep = current[:1]
        _delete(client, [d for d in documents if d not in keep])
    except Exception:
        # One bad article should not stop the rest; the next run retries it.
        log.exception("Failed to sync %s", article.filename)
        return "failed", 0

    if current:
        return "skipped", 0
    status = "updated" if documents else "added"
    log.info("%s %s", status, article.filename)
    return status, estimate_chunks(text)


def _upload(
    client: genai.Client, store: str, article: Article, text: str, digest: str
) -> None:
    operation = client.file_search_stores.upload_to_file_search_store(
        file_search_store_name=store,
        file=io.BytesIO(text.encode("utf-8")),
        config={
            "display_name": article.title,
            "mime_type": "text/markdown",
            "custom_metadata": [
                {"key": "article_id", "string_value": str(article.id)},
                {"key": "url", "string_value": article.url},
                {"key": "hash", "string_value": digest},
            ],
            "chunking_config": {
                "white_space_config": {
                    "max_tokens_per_chunk": MAX_TOKENS_PER_CHUNK,
                    "max_overlap_tokens": OVERLAP_TOKENS,
                }
            },
        },
    )
    deadline = time.monotonic() + UPLOAD_TIMEOUT
    while not operation.done:
        if time.monotonic() > deadline:
            raise TimeoutError(f"Indexing took more than {UPLOAD_TIMEOUT}s")
        time.sleep(POLL_INTERVAL)
        operation = client.operations.get(operation)
    if operation.error:
        raise RuntimeError(f"Indexing failed: {operation.error}")


def _get_or_create_store(client: genai.Client) -> str:
    for store in client.file_search_stores.list():
        if store.display_name == STORE_NAME:
            return store.name
    store = client.file_search_stores.create(config={"display_name": STORE_NAME})
    log.info("Created store %s", store.name)
    return store.name


def _documents_by_article(client: genai.Client, store: str) -> dict[str, list]:
    documents = defaultdict(list)
    for document in client.file_search_stores.documents.list(parent=store):
        documents[_metadata(document).get("article_id")].append(document)
    return dict(documents)


def _metadata(document: types.Document) -> dict[str, str]:
    return {m.key: m.string_value for m in document.custom_metadata or []}


def _delete(client: genai.Client, documents: list[types.Document]) -> None:
    for document in documents:
        client.file_search_stores.documents.delete(
            name=document.name, config={"force": True}
        )


def prepare_text(article: Article) -> str:
    """Repeat the article URL under each section heading.

    The assistant only sees the retrieved chunks, so a URL that appears just once
    at the top of the file could not be cited from later chunks.
    """
    lines = []
    in_code = False
    for line in article.markdown.splitlines():
        lines.append(line)
        if line.lstrip("> ").startswith("```"):
            in_code = not in_code
        elif not in_code and line.startswith(("## ", "### ")):
            lines += ["", f"Article URL: {article.url}"]
    return "\n".join(lines) + "\n"


def content_hash(text: str) -> str:
    """Hash the text and chunk settings, so changing either triggers a re-upload."""
    key = f"{MAX_TOKENS_PER_CHUNK}:{OVERLAP_TOKENS}:{text}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def estimate_chunks(text: str) -> int:
    """Estimate chunks from the word count; the API does not report the real number."""
    words = len(text.split())
    step = MAX_TOKENS_PER_CHUNK - OVERLAP_TOKENS
    return max(1, math.ceil((words - OVERLAP_TOKENS) / step))
