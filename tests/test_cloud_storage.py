"""Offline cloud integration tests with synthetic documents."""

import json
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from docx import Document

from tech_trends.ingestion.metadata import (
    MANIFEST_SCHEMA,
    SCHEMA,
    document_text,
    load_metadata,
    sync_rows,
)
from tech_trends.storage import gcs, settings


class CloudTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bucket = MagicMock()
        self.bucket.name = "test-bucket"
        self.objects: dict[str, MagicMock] = {}
        self.bucket.list_blobs.side_effect = lambda prefix: [
            b for k, b in self.objects.items() if k.startswith(prefix)
        ]
        self.bucket.get_blob.side_effect = self.objects.get
        self.bucket.blob.side_effect = self.blob
        for mock in (
            patch.object(gcs, "get_bucket", return_value=self.bucket),
            patch.object(settings, "GCS_BUCKET_NAME", "test-bucket"),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def blob(self, name: str) -> MagicMock:
        blob = MagicMock()
        blob.name = name

        def upload(data: bytes, content_type: str, if_generation_match: int) -> None:
            self.assertEqual(
                if_generation_match,
                self.objects[name].generation if name in self.objects else 0,
            )
            blob.generation = if_generation_match + 1
            blob.data = data
            self.objects[name] = blob

        blob.upload_from_string.side_effect = upload
        return blob

    def test_sync_and_update(self) -> None:
        file = self.root / "news.txt"
        file.write_text("Source: https://example.org\n\nTitle: Example\n\nPrivate body")
        (self.root / ".env").write_text("private")
        (self.root / ".hidden.txt").write_text("private")
        (self.root / "alias.txt").symlink_to(file)
        first = gcs.upload_directory(self.root)
        self.assertEqual(first["uploaded"], 1)
        self.assertEqual(len(self.objects), 2)
        manifest = self.objects[str(first["manifest_uri"]).split("/", 3)[3]].data
        self.assertNotIn(b"Private body", manifest)
        self.assertEqual(json.loads(manifest)["title"], "Example")
        self.assertEqual(
            set(json.loads(manifest)), {field.name for field in MANIFEST_SCHEMA}
        )
        again = gcs.upload_directory(self.root)
        self.assertEqual(again["skipped"], 1)
        self.assertEqual(again["manifest_uri"], first["manifest_uri"])
        file.write_text("Changed")
        self.assertEqual(gcs.upload_directory(self.root)["updated"], 1)

    def test_resume_after_failure(self) -> None:
        for name in ("a.txt", "b.txt"):
            (self.root / name).write_text(name)
        self.bucket.blob.side_effect = [self.blob("raw/a.txt"), OSError("interrupted")]
        with self.assertRaises(OSError):
            gcs.upload_directory(self.root)
        self.assertEqual(list(self.objects), ["raw/a.txt"])
        self.bucket.blob.side_effect = self.blob
        result = gcs.upload_directory(self.root)
        self.assertEqual(
            (result["skipped"], result["uploaded"], result["documents"]), (1, 1, 2)
        )

    def test_reject_empty_and_external(self) -> None:
        with self.assertRaises(ValueError):
            gcs.upload_directory(self.root)
        with self.assertRaises(ValueError):
            load_metadata("gs://other/processed/manifests/*.jsonl")

    def manifest(self) -> tuple[str, dict]:
        source = self.root / "news.txt"
        source.write_text(
            "Source: https://WWW.Example.org/a#section\n\nTLDR: https://tldr.tech/data/2026-12-25\nTitle: Example\n\nOriginal summary.\n\nTitle: Part two"
        )
        uri = str(gcs.upload_directory(self.root)["manifest_uri"])
        blob = self.objects[uri.split("/", 3)[3]]
        blob.download_as_bytes.return_value = blob.data
        self.bucket.blob.side_effect = self.objects.__getitem__
        return uri, json.loads(blob.data)

    @patch("tech_trends.ingestion.metadata.get_bigquery_client")
    def test_load_merge(self, factory: MagicMock) -> None:
        client = factory.return_value
        client.project = "test-project"
        client.get_table.return_value.schema = MANIFEST_SCHEMA
        uri, _ = self.manifest()
        with patch.object(settings, "DATA_ROOT", self.root):
            load_metadata(uri)
        stage = client.create_table.call_args_list[0].args[0]
        self.assertIsNotNone(stage.expires)
        config = client.load_table_from_json.call_args.kwargs["job_config"]
        self.assertEqual(config.write_disposition, "WRITE_EMPTY")
        client.load_table_from_json.return_value.result.assert_called_once()
        loaded = client.load_table_from_json.call_args.args[0][0]
        self.assertEqual(
            loaded["document_text"], "Original summary.\n\nTitle: Part two"
        )
        self.assertEqual(loaded["publication_date"], "2026-12-25")
        self.assertEqual(loaded["source_domain"], "example.org")
        self.assertEqual(len(loaded["document_id"]), 64)
        client.update_table.assert_called_once()
        self.assertEqual(client.get_table.return_value.schema, SCHEMA)
        query = client.query.call_args
        self.assertIn("T.relative_path = S.relative_path", query.args[0])
        self.assertIn("ingested_at = CURRENT_TIMESTAMP()", query.args[0])
        self.assertNotIn("DELETE", query.args[0])
        self.assertEqual(query.kwargs["job_config"].maximum_bytes_billed, 100_000_000)

    def test_skip_existing(self) -> None:
        _, row = self.manifest()
        client = MagicMock()
        client.get_table.return_value.schema = SCHEMA
        client.query.return_value.result.return_value = [row]
        sync_rows([row], client)
        client.load_table_from_json.assert_not_called()
        client.create_table.assert_not_called()

    def test_changed_files_and_failed_load_do_not_merge(self) -> None:
        _, row = self.manifest()
        client = MagicMock()
        client.project = "test-project"
        client.get_table.return_value.schema = MANIFEST_SCHEMA
        client.load_table_from_json.return_value.result.side_effect = RuntimeError(
            "failed"
        )
        with patch.object(settings, "DATA_ROOT", self.root):
            with self.assertRaises(RuntimeError):
                sync_rows([row], client)
            (self.root / "news.txt").write_text("Different")
            with self.assertRaisesRegex(ValueError, "differs"):
                sync_rows([row], client)
        client.query.assert_not_called()
        client.update_table.assert_not_called()

    def test_formats(self) -> None:
        self.assertIsNone(document_text(b"image", ".jpeg"))
        self.assertEqual(
            document_text(b"Source: https://example.com\r\n\r\nBody", ".txt"), "Body"
        )
        word = Document()
        word.add_paragraph("First")
        word.add_table(rows=1, cols=1).cell(0, 0).text = "Second"
        data = BytesIO()
        word.save(data)
        self.assertEqual(document_text(data.getvalue(), ".docx"), "First\nSecond")

    def test_same_url_across_feeds_and_missing_date(self) -> None:
        _, row = self.manifest()
        from tech_trends.ingestion.metadata import enrich

        path = self.root / "news.txt"
        first = enrich(row, path)
        second = enrich(
            {
                **row,
                "relative_path": "another/news.txt",
                "source_url": "https://WWW.Example.org/a",
                "newsletter_url": None,
            },
            path,
        )
        self.assertEqual(first["document_id"], second["document_id"])
        self.assertIsNone(second["publication_date"])
        offline = enrich({**row, "source_url": None}, path)
        self.assertNotEqual(first["document_id"], offline["document_id"])
        self.assertIsNone(offline["source_domain"])
