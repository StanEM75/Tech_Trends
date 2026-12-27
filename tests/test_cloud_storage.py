"""Offline cloud integration tests with synthetic documents."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from tech_trends.ingestion.metadata import SCHEMA, load_metadata
from tech_trends.storage import bigquery, gcs, settings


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
        self.assertEqual(set(json.loads(manifest)), {field.name for field in SCHEMA})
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

    @patch.object(bigquery, "get_bigquery_client")
    def test_load_merge(self, factory: MagicMock) -> None:
        client = factory.return_value
        client.project = "test-project"
        uri = "gs://test-bucket/processed/manifests/" + "a" * 64 + ".jsonl"
        load_metadata(uri)
        stage = client.create_table.call_args_list[0].args[0]
        self.assertIsNotNone(stage.expires)
        config = client.load_table_from_uri.call_args.kwargs["job_config"]
        self.assertEqual(config.write_disposition, "WRITE_EMPTY")
        client.load_table_from_uri.return_value.result.assert_called_once()
        query = client.query.call_args
        self.assertIn("T.relative_path = S.relative_path", query.args[0])
        self.assertNotIn("DELETE", query.args[0])
        self.assertEqual(query.kwargs["job_config"].maximum_bytes_billed, 100_000_000)
        client.load_table_from_uri.return_value.result.side_effect = RuntimeError(
            "failed"
        )
        with self.assertRaises(RuntimeError):
            load_metadata(uri)
        client.query.assert_called_once()
