from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
import trafilatura

# Sources manually inputted to scrape articles from
SOURCES = [
    {
        "name": "csis_ai",
        "topic_url": "https://www.csis.org/topics/artificial-intelligence",
        "base_url": "https://www.csis.org",
        "output_dir": Path("../../data/defense_tech/csis"),
        "url_patterns": ["/analysis/", "/commentary/", "/blogs/", "/reports/"],
    },
    {
        "name": "a16z_infra",
        "topic_url": "https://a16z.com/infra/",
        "base_url": "https://a16z.com",
        "output_dir": Path("../../data/ai_infrastructure/a16z"),
        "url_patterns": ["/analysis/", "/commentary/", "/blogs/", "/reports/"],
    },
    {
        "name": "semianalysis_ai_infra",
        "topic_url": "https://semianalysis.com/tag/ai-infrastructure/",
        "base_url": "https://semianalysis.com",
        "output_dir": Path("../../data/ai_infrastructure/semianalysis"),
        "url_patterns": ["/202", "/2024/", "/2025/", "/2026/"],
    }
]

# Function to scrape articles mentioned in the source dictionary
def collect_links(source: dict) -> list[str]:
    html = requests.get(source["topic_url"], timeout=20).text
    soup = BeautifulSoup(html, "html.parser")

    links = set()

    for a in soup.find_all("a", href=True):
        href = a["href"]

        if any(pattern in href for pattern in source["url_patterns"]):
            links.add(urljoin(source["base_url"], href))

    return sorted(links)

# Save article content to a text file in the specified output directory
def save_article(url: str, output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)

    html = requests.get(url, timeout=20).text

    text = trafilatura.extract(
        html,
        include_comments=False,
        include_tables=True,
        output_format="txt",
    )

    if not text or len(text.strip()) < 500:
        print(f"❌ Texte insuffisant : {url}")
        return

    filename = url.rstrip("/").split("/")[-1] or "article"
    path = output_dir / f"{filename}.txt"

    if path.exists():
        print(f"⏭️ Déjà existant : {path}")
        return

    path.write_text(
        f"Source: {url}\n\n{text}",
        encoding="utf-8",
    )

    print(f"✅ Article sauvegardé : {path}")

# Main function to orchestrate the process of each source, collect of links, and articles saves
def process_source(source: dict):
    print(f"\n=== Source : {source['name']} ===")

    urls = collect_links(source)
    print(f"{len(urls)} liens trouvés")

    for url in urls:
        save_article(url, source["output_dir"])


if __name__ == "__main__":
    for source in SOURCES:
        process_source(source)