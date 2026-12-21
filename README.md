# kb-sync

Daily job that scrapes a support help center into clean Markdown and syncs the changes to a Gemini File Search store, which a support assistant answers from.

`main.py` runs `scraper.py` (Zendesk API → Markdown), then `uploader.py` (delta → Gemini), then `joblog.py` (log → GitHub Gist).

## Setup

Requires Python 3.12 and a [Gemini API key](https://aistudio.google.com/apikey).

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.sample .env    # then set API_KEY
```

## Run locally

```bash
python main.py         # articles are written to articles/<slug>.md
python -m pytest       # tests, no API key needed
```

Ask the assistant from a small web page, then open http://localhost:8000:

```bash
uvicorn web:app
```

With Docker (runs once, exits 0 on success and 1 if anything failed):

```bash
docker build -t main.py .
docker run --rm -e API_KEY=... main.py
```

## How it works

- **Delta detection:** each document in the store carries its article id and a SHA-256 content hash as metadata. Unchanged articles are skipped, changed ones are uploaded before the old version is deleted, and unpublished ones are removed. The container needs no saved state.
- **Chunking:** 400 tokens with a 40-token overlap, large enough to keep most how-to steps together. The assistant only sees retrieved chunks, so the `Article URL:` line is repeated under each H2/H3 heading to keep answers citable.
- **Chunk count:** I found no way to read it from the Gemini API, so the logged number is an estimate based on word count. The first full run embedded 399 files, about 1,149 chunks.

## Daily job

Runs on Railway every day at 01:00 UTC and logs `added`, `updated`, `skipped`, `removed` and `failed`.

**Logs:** [last run](https://gist.github.com/ThaoDungne/5eacd977f63794e05792e46da01f2dc6) (earlier runs are under the gist's *Revisions* tab)

## Sample answer

"How do I add a YouTube video?", asked on the local web page (`web.py`), which queries the same store with the system prompt from the brief:

![Assistant answering the YouTube question with a cited article URL](docs/sample-answer.png)
