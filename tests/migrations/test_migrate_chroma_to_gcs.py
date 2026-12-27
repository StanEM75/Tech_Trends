"""Test migration without contacting ChromaDB, GCS or Ollama."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

import numpy as np
from google.api_core.exceptions import NotFound

from tech_trends.migrations import migrate_chroma_to_gcs as migration
from tech_trends.storage import gcs, settings


class MigrationTests(TestCase):
    def setUp(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.collection = MagicMock()
        self.collection.configuration = {"hnsw": {"space": "l2"}}
        self.collection.count.return_value = 1
        self.text = "Une idée originale"
        identity = ("test.txt", 0, 0, settings.EMBEDDING_MODEL, self.text)
        self.key = hashlib.sha256(repr(identity).encode()).hexdigest()
        self.vector = np.full(migration.DIMENSION, 0.123456789012345)
        self.collection.get.return_value = {
            "ids": [self.key],
            "documents": [self.text],
            "metadatas": [{"source": "test.txt", "page": 0}],
            "embeddings": [self.vector],
        }
        self.hashes = MagicMock(return_value={"test.txt": "a" * 64})
        self.write = MagicMock(side_effect=self.upload)
        for mock in (
            patch.object(migration, "document_hashes", self.hashes),
            patch.object(gcs, "read_embedding_object", self.download),
            patch.object(gcs, "write_embedding_object", self.write),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def upload(
        self, name: str, data: bytes, *, expected_generation: int, content_type: str
    ) -> None:
        self.assertEqual(expected_generation, 0)
        self.assertNotIn(name, self.objects)
        self.objects[name] = data

    def download(
        self, name: str, *, expected_sha256: str | None = None
    ) -> gcs.EmbeddingObject:
        if name not in self.objects:
            raise NotFound("Missing object")
        data = self.objects[name]
        digest = hashlib.sha256(data).hexdigest()
        if expected_sha256 and expected_sha256 != digest:
            raise ValueError("Checksum mismatch")
        return gcs.EmbeddingObject(data, 1, digest)

    def test_round_trip_and_retry(self) -> None:
        plan = migration.migrate(self.collection)
        self.write.assert_not_called()
        self.assertEqual(migration.migrate(self.collection, publish=True), plan)
        self.assertEqual(list(self.objects)[-1], migration.CURRENT)
        data = self.objects[plan["parts"][0]["name"]]
        row = migration.pq.read_table(migration.pa.BufferReader(data)).to_pylist()[0]
        self.assertEqual(row["text"], self.text)
        self.assertEqual(row["embedding_id"], self.key)
        np.testing.assert_array_equal(row["embedding"], self.vector)
        self.write.reset_mock()
        migration.migrate(self.collection, publish=True)
        self.write.assert_not_called()
        self.collection.add.assert_not_called()
        self.collection.delete.assert_not_called()

    def test_interruption_then_resume(self) -> None:
        values = self.hashes.return_value
        self.hashes.side_effect = [values, {}, values, values]
        with self.assertRaisesRegex(ValueError, "inventory changed"):
            migration.migrate(self.collection, publish=True)
        self.assertNotIn(migration.CURRENT, self.objects)
        self.write.reset_mock()
        migration.migrate(self.collection, publish=True)
        self.write.assert_called_once()
        self.assertEqual(self.write.call_args.args[0], migration.CURRENT)

    def test_corrupt_part_blocks_publication(self) -> None:
        plan = migration.migrate(self.collection)
        self.objects[plan["parts"][0]["name"]] = b"invalid"
        with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
            migration.migrate(self.collection, publish=True)
        self.write.assert_not_called()

    def test_foreign_manifest_is_preserved(self) -> None:
        self.objects[migration.CURRENT] = b"another snapshot"
        with self.assertRaises((NotFound, ValueError)):
            migration.migrate(self.collection, publish=True)
        self.write.assert_not_called()

    def test_invalid_vector_and_id(self) -> None:
        self.vector[0] = np.nan
        with self.assertRaisesRegex(ValueError, "embedding"):
            migration.migrate(self.collection, publish=True)
        self.vector[0] = 1
        self.collection.get.return_value["documents"] = ["Changed"]
        with self.assertRaisesRegex(ValueError, "Chunk ID"):
            migration.migrate(self.collection, publish=True)
        self.write.assert_not_called()


class SourceTests(TestCase):
    @patch.object(gcs, "get_bucket")
    def test_document_mismatch(self, bucket: MagicMock) -> None:
        with TemporaryDirectory() as temp:
            path = Path(temp) / "file.txt"
            path.write_text("changed")
            bucket.return_value.list_blobs.return_value = []
            with self.assertRaisesRegex(ValueError, "raw inventory"):
                migration.document_hashes({path.name}, Path(temp))
