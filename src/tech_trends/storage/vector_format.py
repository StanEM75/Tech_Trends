"""Parquet format shared by the initial migration and incremental indexing."""

import pyarrow as pa
import pyarrow.parquet as pq

DIMENSION = 768
BATCH_SIZE = 512
CURRENT = "current.json"
SCHEMA = pa.schema(
    [
        ("embedding_id", pa.string()),
        ("relative_path", pa.string()),
        ("document_hash", pa.string()),
        ("page_number", pa.int32()),
        ("chunk_index", pa.int32()),
        ("text", pa.string()),
        ("embedding", pa.list_(pa.float64(), DIMENSION)),
    ]
)


def encode(table: pa.Table) -> bytes:
    output = pa.BufferOutputStream()
    pq.write_table(table, output, compression="zstd", use_dictionary=False)
    return output.getvalue().to_pybytes()
