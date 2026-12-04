"""Persistent JSON cache shared by embeddings and grounded generation."""
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, Callable


def request_key(operation, request, embedding_model):
    payload = json.dumps([embedding_model, operation, request], sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def cache_contains(database, operation, request, embedding_model):
    if not database.exists():
        return False
    with closing(sqlite3.connect(database)) as conn:
        return conn.execute("SELECT 1 FROM responses WHERE key = ?",
                            (request_key(operation, request, embedding_model),)).fetchone() is not None


def cached_call(
    database: Path,
    operation: str,
    request: dict[str, Any],
    compute: Callable[[], Any],
    *, embedding_model: str,
) -> Any:
    """Cache a JSON result by endpoint and complete request, including model."""
    key = request_key(operation, request, embedding_model)
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=180)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS responses (key TEXT PRIMARY KEY, result TEXT NOT NULL)")
        # Serialize misses so two workers cannot both bill the same request.
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT result FROM responses WHERE key = ?", (key,)).fetchone()
        if row is not None:
            return json.loads(row[0])
        result = compute()
        serialized = json.dumps(result, allow_nan=False)
        conn.execute("INSERT INTO responses VALUES (?, ?)", (key, serialized))
        return json.loads(serialized)


def cached_batch(database, operation, requests, compute, *, embedding_model):
    """Commit a batch of cache misses while retaining individual request keys."""
    keys = [request_key(operation, request, embedding_model) for request in requests]
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=180)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS responses (key TEXT PRIMARY KEY, result TEXT NOT NULL)")
        conn.execute("BEGIN IMMEDIATE")
        results = {}
        missing = {}
        for key, request in zip(keys, requests, strict=True):
            row = conn.execute("SELECT result FROM responses WHERE key = ?", (key,)).fetchone()
            if row is None:
                missing[key] = request
            else:
                results[key] = json.loads(row[0])
        if missing:
            values = compute(list(missing.values()))
            for key, value in zip(missing, values, strict=True):
                conn.execute("INSERT INTO responses VALUES (?, ?)", (key, json.dumps(value, allow_nan=False)))
                results[key] = value
        return [results[key] for key in keys]
