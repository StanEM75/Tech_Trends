import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from langchain_chroma import Chroma
from langchain_core.embeddings import DeterministicFakeEmbedding

from tech_trends.ingestion import ingest_and_chunk as ingestion
from tech_trends.ingestion.scrape_sources import SOURCES, extract_tldr_articles
from tech_trends.retrieval.retriever import retrieve_context


class TestRetrieval(unittest.TestCase):
    def test_ingest_refresh_and_retrieve(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "example.txt"
            path.write_text("AI accelerators", encoding="utf-8")
            db = Chroma(
                collection_name="test_retrieval",
                embedding_function=DeterministicFakeEmbedding(size=16),
                persist_directory=str(root / "index"),
            )
            with (
                patch.object(ingestion.settings, "DATA_ROOT", root),
                patch.object(ingestion, "connect", return_value=db),
            ):
                self.assertEqual(
                    ingestion.build_tech_trends_vector_db()["chunks_created"], 1
                )
                self.assertEqual(
                    ingestion.build_tech_trends_vector_db()["chunks_created"], 0
                )
                path.write_text("Optical chips", encoding="utf-8")
                self.assertEqual(
                    ingestion.build_tech_trends_vector_db()["chunks_removed"], 1
                )
                context, docs = retrieve_context(db, "Optical chips", k=1)
                self.assertEqual(len(docs), 1)
                self.assertIn("Optical chips", context)
                self.assertIn("example.txt", context)
                path.unlink()
                with self.assertRaises(ValueError):
                    ingestion.build_tech_trends_vector_db()
                self.assertEqual(len(db.get()["ids"]), 1)

    def test_tldr_short_summary(self) -> None:
        self.assertEqual(sum(s.get("source_type") == "rss" for s in SOURCES), 5)
        html = b'<article><a href="https://example.org/a?utm_source=tldr"><h3>AI</h3></a><div class="newsletter-html">Short summary</div></article>'
        articles = list(extract_tldr_articles(html, "https://tldr.tech/ai/2026-12-25"))
        self.assertEqual(articles[0][0], "https://example.org/a")
        self.assertIn("Short summary", articles[0][1])
