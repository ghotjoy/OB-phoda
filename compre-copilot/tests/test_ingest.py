import json
import sqlite3
from zipfile import ZipFile

import pymupdf
import pytest

from compre_copilot.ingest import ingest_course, document_chunks, windows


def test_ingest_repeat_and_empty_input_rollback(tmp_path):
    folder = tmp_path / 'material' / 'readings'
    folder.mkdir(parents=True)
    path = folder / 'notes.pdf'
    with pymupdf.open() as doc:
        for line in ('Graph theory', 'Trees'):
            doc.new_page().insert_text((72, 72), line)
        doc.set_page_labels([dict(startpage=0, prefix='', style='r', firstpagenum=1)])
        doc.save(path)
    db = tmp_path / 'db'
    config = {'data_dir': 'material', 'sources': {'handout': 'readings'}}
    for _ in range(2):
        assert ingest_course(config, tmp_path, db) == {'handout': 2}
    with pytest.raises(ValueError):
        ingest_course({'data_dir': 'absent', 'sources': config['sources']}, tmp_path, db)
    with sqlite3.connect(db) as conn:
        rows = [json.loads(row[0]) for row in conn.execute('SELECT payload FROM chunks ORDER BY ordinal')]
    assert [(r['page'], r['printed_label'], r['text']) for r in rows] == [(1, 'i', 'Graph theory'), (2, 'ii', 'Trees')]


def test_slide_order_and_merged_citation(tmp_path):
    path = tmp_path / 'lecture.pptx'
    with ZipFile(path, 'w') as deck:
        deck.writestr('ppt/presentation.xml', '<presentation xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sldIdLst><sldId r:id="two"/><sldId r:id="one"/></sldIdLst></presentation>')
        deck.writestr('ppt/_rels/presentation.xml.rels', '<Relationships><Relationship Id="one" Target="slides/slide1.xml"/><Relationship Id="two" Target="slides/slide2.xml"/></Relationships>')
        for n in (1, 2):
            deck.writestr(f'ppt/slides/slide{n}.xml', f'<s><p><r><t>Topic {n}</t></r></p></s>')
    chunk, = document_chunks(path, tmp_path, 'slide')
    assert (chunk.page, chunk.end_page, chunk.text) == (1, 2, 'Topic 2\nTopic 1')


def test_textbook_window_overlap():
    chunks = list(windows(' '.join(str(i) for i in range(510))))
    assert len(chunks) == 2
    assert chunks[0].split()[-35:] == chunks[1].split()[:35]
    assert chunks[1].endswith('509')
