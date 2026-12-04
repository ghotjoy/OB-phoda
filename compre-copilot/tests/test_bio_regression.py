"""Read-only checks against the installed course baseline."""
import hashlib
import json
import sqlite3
from contextlib import closing

import pytest
import yaml

from compre_copilot.exam_analysis import exam_records
from compre_copilot.ingest import ROOT


def test_bio_marks_and_non_slide_payload_hash():
    database=ROOT/'.state/bio_f311/chunks.sqlite'
    if not database.exists():
        pytest.skip('BIO F311 corpus is not installed')
    digest=hashlib.sha256()
    chunks=[]
    with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True)) as conn:
        for (payload,) in conn.execute('SELECT payload FROM chunks ORDER BY doc_id, ordinal'):
            record=json.loads(payload)
            if record['doc_type']!='slide':
                chunks.append(record)
                digest.update(payload.encode()+b'\n')
    assert digest.hexdigest()=='741826c4e3ab764931bb61cdb3255ee6eb1df6b3004ffdaf6f1f727aae402b1f'
    settings=yaml.safe_load((ROOT/'configs/bio_f311.yaml').read_text())['exam_analytics']
    records, totals, _, failures=exam_records(chunks,settings)
    assert not failures and len(records)==124
    assert dict(totals)=={2021:70,2022:70,2023:80,2024:80,2025:70}
