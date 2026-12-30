"""Incremental indexing against in-memory GCS objects and synthetic embeddings."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from google.api_core.exceptions import NotFound, PreconditionFailed

from tech_trends.ingestion import gcs_index as index
from tech_trends.storage import gcs, settings


class IndexTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store: dict[str, gcs.EmbeddingObject] = {}
        self.model = MagicMock()
        self.model.return_value.embed_documents.side_effect = lambda texts: [
            [0.5] * index.DIMENSION for _ in texts
        ]
        self.bucket = MagicMock()
        self.write = MagicMock(side_effect=self.put)
        for mock in (
            patch.object(settings, "DATA_ROOT", self.root),
            patch.object(settings, "GCS_BUCKET_NAME", "test"),
            patch.object(gcs, "get_bucket", return_value=self.bucket),
            patch.object(gcs, "write_embedding_object", self.write),
            patch.object(gcs, "read_embedding_object", self.get),
            patch.object(index, "OllamaEmbeddings", self.model),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        self.source = self.root / "one.txt"
        self.source.write_text("Première édition")
        key, _, doc = next(index.iter_chunks(index.load_documents(self.root)))
        row = {
            "embedding_id": key,
            "relative_path": "one.txt",
            "page_number": 0,
            "chunk_index": 0,
            "document_hash": hashlib.sha256(self.source.read_bytes()).hexdigest(),
            "text": doc.page_content,
            "embedding": [0.2] * index.DIMENSION,
        }
        part = index.ensure_part([row], embed=False)
        self.manifest = {
            "version": 1,
            "collection": settings.COLLECTION,
            "model": settings.EMBEDDING_MODEL,
            "dimension": index.DIMENSION,
            "dtype": "float64",
            "metric": "l2",
            "rows": 1,
            "documents": 1,
            "parts": [part],
        }
        self.put(
            index.CURRENT,
            json.dumps(self.manifest).encode(),
            expected_generation=0,
            content_type="application/json",
        )
        self.write.reset_mock()

    def put(
        self, name: str, data: bytes, *, expected_generation: int, content_type: str
    ) -> gcs.EmbeddingObject:
        old = self.store.get(name)
        if expected_generation != (old.generation if old else 0):
            raise PreconditionFailed("Conflict")
        obj = gcs.EmbeddingObject(
            data, expected_generation + 1, hashlib.sha256(data).hexdigest()
        )
        self.store[name] = obj
        return obj

    def get(
        self, name: str, *, expected_sha256: str | None = None
    ) -> gcs.EmbeddingObject:
        if name not in self.store:
            raise NotFound("Missing")
        obj = self.store[name]
        if expected_sha256 and obj.sha256 != expected_sha256:
            raise ValueError("Invalid hash")
        return obj

    def refresh(self) -> dict:
        rows = [
            json.dumps(
                {
                    "relative_path": p.name,
                    "content_hash": hashlib.sha256(p.read_bytes()).hexdigest(),
                }
            )
            for p in self.root.iterdir()
        ]
        data = "\n".join(rows).encode()
        self.bucket.blob.return_value.download_as_bytes.return_value = data
        return index.refresh_index(
            f"gs://test/processed/manifests/{hashlib.sha256(data).hexdigest()}.jsonl",
            len(rows),
        )

    def test_skip_then_append_and_replace(self) -> None:
        self.assertEqual(self.refresh()["chunks_reused"], 1)
        self.model.assert_not_called()
        self.write.assert_not_called()
        (self.root / "two.txt").write_text("New data")
        self.assertEqual(self.refresh()["chunks_created"], 1)
        self.assertEqual(
            json.loads(self.store[index.CURRENT].data)["parts"][0],
            self.manifest["parts"][0],
        )
        self.source.write_text("Replacement")
        result = self.refresh()
        self.assertEqual((result["chunks_removed"], result["chunks_total"]), (1, 2))
        self.assertEqual(self.refresh()["chunks_created"], 0)
        self.assertEqual(self.model.call_count, 2)

    def test_retry_reuses_completed_batch(self) -> None:
        for i in range(2):
            (self.root / f"new{i}.txt").write_text(f"New {i}")
        call = self.model.return_value.embed_documents
        call.side_effect = [
            [[0.4] * index.DIMENSION],
            ConnectionError("Interrupted"),
            [[0.5] * index.DIMENSION],
        ]
        with patch.object(settings, "EMBEDDING_BATCH_SIZE", 1):
            with self.assertRaises(ConnectionError):
                self.refresh()
            self.assertEqual(self.store[index.CURRENT].generation, 1)
            self.assertEqual(self.refresh()["chunks_total"], 3)
            self.assertEqual(call.call_count, 3)

    def test_refuse_partial_inventory(self) -> None:
        self.source.unlink()
        (self.root / "other.txt").write_text("Other file")
        with self.assertRaisesRegex(ValueError, "missing"):
            self.refresh()
        self.write.assert_not_called()

    def test_invalid_dimension(self) -> None:
        self.source.write_text("Updated")
        self.model.return_value.embed_documents.side_effect = lambda texts: [[1]]
        with self.assertRaisesRegex(ValueError, "invalid vectors"):
            self.refresh()
        self.write.assert_not_called()

    def test_concurrent_update(self) -> None:
        self.source.write_text("Updated")

        def race(*args, **kwargs) -> gcs.EmbeddingObject:
            if args[0] == index.CURRENT:
                raise PreconditionFailed("Conflict")
            return self.put(*args, **kwargs)

        self.write.side_effect = race
        with self.assertRaises(PreconditionFailed):
            self.refresh()
        self.assertEqual(self.store[index.CURRENT].generation, 1)

    def test_corrupt_part(self) -> None:
        name = self.manifest["parts"][0]["name"]
        self.store[name] = gcs.EmbeddingObject(b"broken", 1, "wrong")
        with self.assertRaisesRegex(ValueError, "Invalid hash"):
            self.refresh()
        self.write.assert_not_called()
