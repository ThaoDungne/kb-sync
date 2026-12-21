"""Daily job: scrape the help center and sync the changes to the vector store."""

import io
import logging
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

import joblog
from scraper import scrape
from uploader import make_client, sync


def run(api_key: str) -> int:
    """Run the job once and return the process exit code."""
    articles = scrape(Path("articles"))
    counts = sync(make_client(api_key), articles)
    logging.info(
        "Done: added=%(added)d updated=%(updated)d skipped=%(skipped)d "
        "removed=%(removed)d failed=%(failed)d",
        counts,
    )
    logging.info(
        "Embedded %d files, about %d chunks (estimated)",
        counts["added"] + counts["updated"],
        counts["chunks"],
    )
    return 1 if counts["failed"] else 0


def setup_logging() -> io.StringIO:
    """Log to the console and to a buffer that can be published afterwards."""
    buffer = io.StringIO()
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s UTC %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.StreamHandler(), logging.StreamHandler(buffer)],
        force=True,
    )
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    return buffer


def main() -> int:
    buffer = setup_logging()
    load_dotenv()
    api_key = os.getenv("API_KEY")
    if not api_key:
        logging.error("API_KEY is not set. See .env.sample.")
        return 1

    try:
        exit_code = run(api_key)
    except Exception:
        logging.exception("Job failed")
        exit_code = 1

    gist_id, token = os.getenv("GIST_ID"), os.getenv("GITHUB_TOKEN")
    if gist_id and token:
        joblog.publish(buffer.getvalue(), gist_id, token, secrets=[api_key])
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
