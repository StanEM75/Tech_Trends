from __future__ import annotations

import hashlib
import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import TypedDict
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import requests
import trafilatura
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from tech_trends.ingestion.progress import Progress
from tech_trends.storage.settings import DATA_ROOT


class SourceBase(TypedDict):
    name: str
    output_subdir: str


class Source(SourceBase, total=False):
    """RSS sources provide a feed URL. HTML sources use URL patterns."""

    source_type: str
    feed_url: str
    topic_url: str
    base_url: str
    url_patterns: list[str]


class CollectionStats(TypedDict):
    source: str
    links_found: int
    saved: int
    existing: int
    insufficient: int
    failed: int


SOURCES: list[Source] = [
    {
        "name": "csis_ai",
        "topic_url": "https://www.csis.org/topics/artificial-intelligence",
        "base_url": "https://www.csis.org",
        "output_subdir": "defense_tech/csis",
        "url_patterns": ["/analysis/", "/commentary/", "/blogs/", "/reports/"],
    },
    {
        "name": "a16z_infra",
        "topic_url": "https://a16z.com/infra/",
        "base_url": "https://a16z.com",
        "output_subdir": "ai_infrastructure/a16z",
        "url_patterns": ["/analysis/", "/commentary/", "/blogs/", "/reports/"],
    },
    {
        "name": "semianalysis_ai_infra",
        "topic_url": "https://semianalysis.com/tag/ai-infrastructure/",
        "base_url": "https://semianalysis.com",
        "output_subdir": "ai_infrastructure/semianalysis",
        "url_patterns": ["/202"],
    },
    {
        "name": "google_deepmind",
        "topic_url": "https://deepmind.google/discover/blog/",
        "base_url": "https://deepmind.google",
        "output_subdir": "ai/google_deepmind",
        "url_patterns": ["/discover/blog/", "/blog/"],
    },
    {
        "name": "anthropic_research",
        "topic_url": "https://www.anthropic.com/research",
        "base_url": "https://www.anthropic.com",
        "output_subdir": "ai/anthropic",
        "url_patterns": ["/research/"],
    },
    {
        "name": "hugging_face_blog",
        "topic_url": "https://huggingface.co/blog",
        "base_url": "https://huggingface.co",
        "output_subdir": "ai/hugging_face",
        "url_patterns": ["/blog/"],
    },
    {
        "name": "mit_ai_news",
        "topic_url": "https://news.mit.edu/topic/artificial-intelligence2?type=1",
        "base_url": "https://news.mit.edu",
        "output_subdir": "ai/mit",
        "url_patterns": ["/2025/", "/2026/", "/2027/"],
    },
    {
        "name": "nvidia_technical_blog",
        "topic_url": "https://developer.nvidia.com/blog/",
        "base_url": "https://developer.nvidia.com",
        "output_subdir": "ai_infrastructure/nvidia",
        "url_patterns": ["/blog/"],
    },
    {
        "name": "cisa_advisories",
        "topic_url": "https://www.cisa.gov/news-events/cybersecurity-advisories",
        "base_url": "https://www.cisa.gov",
        "output_subdir": "cybersecurity/cisa",
        "url_patterns": ["/news-events/cybersecurity-advisories/"],
    },
]

TLDR_FEEDS = {
    "ai": "ai/tldr",
    "tech": "general/tldr",
    "data": "data_engineering/tldr",
    "devops": "devops/tldr",
    "founders": "startups/tldr",
}
SOURCES.extend(
    {
        "name": f"tldr_{edition}",
        "source_type": "rss",
        "feed_url": f"https://tldr.tech/api/rss/{edition}",
        "output_subdir": folder,
    }
    for edition, folder in TLDR_FEEDS.items()
)

logger = logging.getLogger(__name__)


def log_retries(response: requests.Response, **_kwargs: object) -> None:
    """Log retry counts without recording request URLs or headers."""
    history = getattr(getattr(response.raw, "retries", None), "history", ())
    if history:
        logger.info(
            "HTTP retries=%d final_status=%d", len(history), response.status_code
        )


def create_session() -> requests.Session:
    retry = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session = requests.Session()
    session.hooks["response"].append(log_retries)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update(
        {
            "User-Agent": "tech-trends-research-bot/1.0",
            "Accept-Language": "en-US,en;q=0.9",
        }
    )
    return session


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path.rstrip("/"),
            "",
            "",
        )
    )


def collect_html_links(source: Source, session: requests.Session) -> list[str]:
    response = session.get(source["topic_url"], timeout=(10, 30))
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    links: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        if any(pattern in href for pattern in source["url_patterns"]):
            links.add(canonicalize_url(urljoin(source["base_url"], href)))

    return sorted(links)


def build_article_path(url: str, output_dir: Path) -> Path:
    slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] or "article"
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", slug).strip("-") or "article"
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    return output_dir / f"{slug[:100]}-{digest}.txt"


def collect_rss_links(source: Source, session: requests.Session) -> list[str]:
    response = session.get(source["feed_url"], timeout=(10, 30))
    response.raise_for_status()
    root = ET.fromstring(response.content)
    edition = source["feed_url"].rsplit("/", 1)[-1]
    pattern = rf"https://tldr\.tech/{re.escape(edition)}/\d{{4}}-\d{{2}}-\d{{2}}"
    links = {
        node.text.strip()
        for node in root.findall("./channel/item/link")
        if node.text and re.fullmatch(pattern, node.text.strip())
    }
    if not links:
        raise ValueError("No valid TLDR issues found in RSS response")
    return sorted(links, reverse=True)


def collect_links(source: Source, session: requests.Session) -> list[str]:
    kind = source.get("source_type", "html")
    if kind == "rss":
        return collect_rss_links(source, session)
    if kind == "html":
        return collect_html_links(source, session)
    raise ValueError(f"Unknown source type: {kind}")


def extract_tldr_articles(html: bytes, issue: str) -> Iterator[tuple[str, str]]:
    """Yield the original link and TLDR summary, without fetching linked sites."""
    soup = BeautifulSoup(html, "html.parser")
    for article in soup.select("article"):
        anchor = article.select_one("a[href]")
        heading = article.find("h3")
        body = article.select_one(".newsletter-html")
        if not (anchor and heading and body):
            continue
        title = heading.get_text(" ", strip=True)
        summary = body.get_text(" ", strip=True)
        if (
            not title
            or not summary
            or re.search(r"\bsponsor(?:ed)?\b", title, re.IGNORECASE)
        ):
            continue
        parts = urlsplit(anchor["href"].replace("&amp;", "&"))
        if parts.scheme not in ("http", "https") or not parts.hostname:
            continue
        # Preserve identifiers such as YouTube's v parameter.
        query = urlencode(
            [
                (key, value)
                for key, value in parse_qsl(parts.query, keep_blank_values=True)
                if not key.lower().startswith("utm_")
            ]
        )
        url = parts._replace(query=query, fragment="").geturl()
        yield url, f"TLDR: {issue}\nTitle: {title}\n\n{summary}"


def save_document(url: str, text: str, output_dir: Path) -> str:
    path = build_article_path(url, output_dir)
    if path.exists():
        return "existing"
    output_dir.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(".tmp")
    temporary_path.write_text(f"Source: {url}\n\n{text}", encoding="utf-8")
    temporary_path.replace(path)
    return "saved"


def save_article(url: str, output_dir: Path, session: requests.Session) -> str:
    # Older local runs stored HTML articles without a URL digest.
    slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] or "article"
    if (output_dir / f"{slug}.txt").is_file() or build_article_path(
        url, output_dir
    ).exists():
        return "existing"
    response = session.get(url, timeout=(10, 45))
    response.raise_for_status()
    text = trafilatura.extract(
        response.text,
        include_comments=False,
        include_tables=True,
        output_format="txt",
        url=url,
    )
    if not text or len(text.strip()) < 500:
        return "insufficient"
    return save_document(url, text, output_dir)


def process_source(source: Source, session: requests.Session) -> CollectionStats:
    output_dir = DATA_ROOT / source["output_subdir"]
    result: CollectionStats = {
        "source": source["name"],
        "links_found": 0,
        "saved": 0,
        "existing": 0,
        "insufficient": 0,
        "failed": 0,
    }
    try:
        urls = collect_links(source, session)
    except (requests.RequestException, ET.ParseError, ValueError) as error:
        logger.error(
            "Link collection failed: source=%s error=%s",
            source["name"],
            type(error).__name__,
        )
        result["failed"] = 1
        return result

    result["links_found"] = len(urls)
    progress = Progress(f"Processing links for {source['name']}", len(urls))
    for index, url in enumerate(urls, start=1):
        try:
            if source.get("source_type") == "rss":
                response = session.get(url, timeout=(10, 45))
                response.raise_for_status()
                documents = list(extract_tldr_articles(response.content, url))
                if not documents:
                    raise ValueError("No usable articles in TLDR issue")
                for link, text in documents:
                    result[save_document(link, text, output_dir)] += 1
            else:
                result[save_article(url, output_dir, session)] += 1
        except (requests.RequestException, ValueError) as error:
            logger.error(
                "Processing failed: source=%s item=%d error=%s",
                source["name"],
                index,
                type(error).__name__,
            )
            result["failed"] += 1

        if index % 10 == 0 or index == len(urls):
            progress.report(index)
    logger.info("Source completed: %s", result)
    return result


def get_data_from_sources() -> list[CollectionStats]:
    """Collect configured HTML sources and TLDR newsletters."""
    with create_session() as session:
        return [process_source(source, session) for source in SOURCES]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    get_data_from_sources()
