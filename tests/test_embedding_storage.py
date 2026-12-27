"""Offline checks for GCS embedding object integrity and concurrency."""

import hashlib
import unittest
from unittest.mock import patch

from google.api_core.exceptions import PreconditionFailed

from tech_trends.storage import gcs


class EmbeddingStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        bucket = patch.object(gcs, "get_bucket")
        self.addCleanup(bucket.stop)
        self.bucket = bucket.start().return_value
        self.blob = self.bucket.blob.return_value
        self.blob.generation = 17
        self.data = b"\x00\x01synthetic"
        self.digest = hashlib.sha256(self.data).hexdigest()
        self.blob.metadata = {"sha256": self.digest}
        self.blob.download_as_bytes.return_value = self.data

    def test_create_and_verify_binary_object(self) -> None:
        name = "model/part-01.parquet"
        written = gcs.write_embedding_object(name, self.data, expected_generation=0)
        self.bucket.blob.assert_called_once_with("embeddings/model/part-01.parquet")
        self.blob.upload_from_string.assert_called_once_with(
            self.data,
            content_type="application/octet-stream",
            if_generation_match=0,
            checksum="crc32c",
        )
        self.assertEqual(self.blob.metadata, {"sha256": self.digest})
        self.assertEqual(written.generation, 17)
        self.assertEqual(
            gcs.read_embedding_object(name, expected_sha256=self.digest), written
        )
        self.blob.download_as_bytes.assert_called_once_with(
            if_generation_match=17, checksum="crc32c", raw_download=True
        )

    def test_concurrent_publication(self) -> None:
        def publish(data: bytes, *, if_generation_match: int, **kwargs: object) -> None:
            if if_generation_match != self.blob.generation:
                raise PreconditionFailed("Stale generation")
            self.blob.generation += 1

        self.blob.upload_from_string.side_effect = publish
        result = gcs.write_embedding_object(
            "current.json", b"{}", expected_generation=17
        )
        self.assertEqual(result.generation, 18)
        for expected in (17, 0):
            with self.subTest(expected=expected), self.assertRaises(PreconditionFailed):
                gcs.write_embedding_object(
                    "current.json", b"{}", expected_generation=expected
                )
        self.assertEqual(self.blob.upload_from_string.call_count, 3)

    def test_corrupt_content(self) -> None:
        self.blob.download_as_bytes.return_value = b"corrupted"
        with self.assertRaisesRegex(ValueError, "integrity check failed"):
            gcs.read_embedding_object("part.parquet")

    def test_missing_or_unexpected_checksum(self) -> None:
        with self.assertRaisesRegex(ValueError, "checksum"):
            gcs.read_embedding_object("part.parquet", expected_sha256="0" * 64)
        self.blob.metadata = None
        with self.assertRaisesRegex(ValueError, "checksum"):
            gcs.read_embedding_object("part.parquet")
        self.blob.download_as_bytes.assert_not_called()

    def test_invalid_inputs_never_reach_storage(self) -> None:
        for name in ("", "../raw/file", "/absolute", "gs://other/key", "a//b", "a/./b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                gcs.read_embedding_object(name)
        for data, generation in [(b"", 0), (self.data, -1)]:
            with self.assertRaises(ValueError):
                gcs.write_embedding_object("part", data, expected_generation=generation)
        self.bucket.blob.assert_not_called()
