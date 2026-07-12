from __future__ import annotations

import hashlib
import logging
import os
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
import trafilatura
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


SOURCES = [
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
        "url_patterns": ["/2024/", "/2025/", "/2026/", "/2027/"],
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


def get_data_from_sources() -> list[dict]:
    """Collect new articles from all configured sources."""
    logger = logging.getLogger(__name__)
    airflow_home = Path(os.getenv("AIRFLOW_HOME", "/usr/local/airflow"))
    output_root = Path(
        os.getenv(
            "TECH_TRENDS_OUTPUT_ROOT",
            airflow_home / "include" / "data",
        )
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

    def collect_links(source: dict, session: requests.Session) -> list[str]:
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

    def save_article(
        url: str,
        output_dir: Path,
        session: requests.Session,
    ) -> str:
        output_dir.mkdir(parents=True, exist_ok=True)
        path = build_article_path(url, output_dir)

        if path.exists():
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

        temporary_path = path.with_suffix(".tmp")
        temporary_path.write_text(
            f"Source: {url}\n\n{text}",
            encoding="utf-8",
        )
        temporary_path.replace(path)
        return "saved"

    def process_source(source: dict, session: requests.Session) -> dict:
        output_dir = output_root / source["output_subdir"]
        urls = collect_links(source, session)
        counters = {
            "saved": 0,
            "existing": 0,
            "insufficient": 0,
            "failed": 0,
        }

        for url in urls:
            try:
                status = save_article(url, output_dir, session)
            except requests.RequestException:
                logger.exception("Unable to download %s", url)
                counters["failed"] += 1
                continue
            counters[status] += 1

        result = {
            "source": source["name"],
            "links_found": len(urls),
            "output_dir": str(output_dir),
            **counters,
        }
        logger.info("Source completed: %s", result)
        return result

    session = create_session()
    return [process_source(source, session) for source in SOURCES]
