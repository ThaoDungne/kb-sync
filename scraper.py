"""Fetch help-center articles from the Zendesk API and save them as clean Markdown."""

import logging
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from markdownify import MarkdownConverter
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

API_URL = "https://support.optisigns.com/api/v2/help_center/en-us/articles.json"
MIN_ARTICLES = 30

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Article:
    id: int
    title: str
    url: str
    markdown: str
    filename: str


def fetch_articles() -> list[dict]:
    """Return every published article, following pagination."""
    session = requests.Session()
    retry = Retry(total=5, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
    session.mount("https://", HTTPAdapter(max_retries=retry))

    # Sorting by creation date keeps pages stable if articles are edited mid-run.
    url = f"{API_URL}?per_page=100&sort_by=created_at&sort_order=asc"
    articles = []
    while url:
        response = session.get(url, timeout=30)
        response.raise_for_status()
        page = response.json()
        articles.extend(page["articles"])
        url = page["next_page"]
    return [a for a in articles if not a["draft"] and a["body"]]


class _Converter(MarkdownConverter):
    def convert_a(self, el, text, parent_tags):
        if el.get("id") and not el.get("href"):  # link target kept by _keep_anchors
            return f'<a id="{el["id"]}"></a>{text}'
        return super().convert_a(el, text, parent_tags)

    def convert_img(self, el, text, parent_tags):
        # By default images inside tables and headings are reduced to their alt text.
        return super().convert_img(el, text, parent_tags - {"_inline"})


def _keep_anchors(soup: BeautifulSoup) -> None:
    """Keep only the anchors that in-page links (href="#...") point to."""
    wanted = {a["href"][1:] for a in soup.select('a[href^="#"]')} - {""}
    for el in soup.find_all(True):
        name = next((n for n in (el.get("id"), el.get("name")) if n in wanted), None)
        el.attrs.pop("id", None)
        el.attrs.pop("name", None)
        if name:
            wanted.discard(name)
            anchor = soup.new_tag("a", id=name)
            if el.name == "a" and not el.get("href"):
                el.insert_before(anchor)
            else:
                paragraph = soup.new_tag("p")
                paragraph.append(anchor)
                el.insert_before(paragraph)


def _replace_videos(soup: BeautifulSoup) -> None:
    """Markdown has no embeds, so turn each one into a link."""
    for el in soup.find_all(["iframe", "video"]):
        source = el.find("source")
        src = el.get("src") or (source.get("src") if source else None)
        if not src:
            el.decompose()
            continue
        link = soup.new_tag("a", href=f"https:{src}" if src.startswith("//") else src)
        link.string = f"Video: {el['title']}" if el.get("title") else "Video"
        paragraph = soup.new_tag("p")
        paragraph.append(link)
        el.replace_with(paragraph)


def _unwrap_callouts(soup: BeautifulSoup) -> None:
    """NOTE/TIP boxes are authored as one-column tables; make them blockquotes."""
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows or any(len(row.find_all(["td", "th"])) > 1 for row in rows):
            continue
        quote = soup.new_tag("blockquote")
        for cell in table.find_all(["td", "th"]):
            block = soup.new_tag("div")
            block.extend(list(cell.contents))
            quote.append(block)
        table.replace_with(quote)


def _clean_headings(soup: BeautifulSoup) -> None:
    """Drop empty headings and redundant bold; reserve H1 for the title."""
    for heading in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        if not heading.get_text(strip=True):
            heading.unwrap()  # may still hold an image
            continue
        for bold in heading.find_all(["strong", "b"]):
            bold.unwrap()
        if heading.name == "h1":
            heading.name = "h2"


def _clean_bold(soup: BeautifulSoup) -> None:
    """Unwrap blank bold tags and join nested or adjacent ones (avoids "****")."""
    for span in soup.find_all("span"):
        span.unwrap()
    for bold in soup.find_all(["strong", "b"]):
        if not bold.get_text(strip=True) or bold.find_parent(["strong", "b"]):
            bold.unwrap()
    for bold in soup.find_all(["strong", "b"]):
        while getattr(bold.next_sibling, "name", None) in ("strong", "b"):
            following = bold.next_sibling.extract()
            bold.extend(list(following.contents))


def html_to_markdown(html: str) -> str:
    soup = BeautifulSoup(html.replace("\xa0", " ").replace("&nbsp;", " "), "html.parser")
    for el in soup.find_all(["script", "style", "nav", "form", "button"]):
        el.decompose()
    for br in soup.select("pre br"):
        br.replace_with("\n")
    _keep_anchors(soup)
    _replace_videos(soup)
    _unwrap_callouts(soup)
    _clean_headings(soup)
    _clean_bold(soup)
    markdown = _Converter(
        heading_style="ATX",
        bullets="-",
        table_infer_header=True,
        escape_underscores=False,
    ).convert_soup(soup)
    return _tidy(markdown)


def _tidy(markdown: str) -> str:
    """Trim trailing spaces and extra blank lines, leaving code blocks untouched."""
    parts = re.split(r"(^```.*?^```$)", markdown, flags=re.M | re.S)
    for i in range(0, len(parts), 2):
        text = re.sub(r"[ \t]+$", "", parts[i], flags=re.M)
        parts[i] = re.sub(r"\n{3,}", "\n\n", text)
    return "".join(parts).strip()


def slugify(title: str) -> str:
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    ascii_title = ascii_title.replace("'", "").lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_title).strip("-")[:100].rstrip("-")


def build_articles(raw_articles: list[dict]) -> list[Article]:
    slugs = {a["id"]: slugify(a["title"]) or str(a["id"]) for a in raw_articles}
    counts = Counter(slugs.values())
    articles = []
    for raw in raw_articles:
        slug = slugs[raw["id"]]
        if counts[slug] > 1:
            slug = f"{slug}-{raw['id']}"
        title = raw["title"].strip()
        # The "Article URL:" line is what the assistant cites.
        header = f"# {title}\n\nArticle URL: {raw['html_url']}"
        markdown = f"{header}\n\n{html_to_markdown(raw['body'])}\n"
        articles.append(Article(raw["id"], title, raw["html_url"], markdown, f"{slug}.md"))
    return articles


def save_articles(articles: list[Article], out_dir: Path) -> None:
    """Write one file per article, removing files from earlier runs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.md"):
        old.unlink()
    for article in articles:
        (out_dir / article.filename).write_text(article.markdown, encoding="utf-8")


def scrape(out_dir: Path) -> list[Article]:
    articles = build_articles(fetch_articles())
    if len(articles) < MIN_ARTICLES:
        raise RuntimeError(f"Only {len(articles)} articles found, expected {MIN_ARTICLES}+")
    save_articles(articles, out_dir)
    log.info("Scraped %d articles into %s/", len(articles), out_dir)
    return articles
