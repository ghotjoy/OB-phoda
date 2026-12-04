import json
import sqlite3

import pymupdf

from compre_copilot.ingest import ingest_course


def test_pdf_slide_ranges_labels_and_pages_without_text(tmp_path):
    slides = tmp_path / 'uploads' / 'slides'
    slides.mkdir(parents=True)
    doc_id = 'slides/deck.pdf'
    config = {
        'data_dir': 'course',
        'sources': {'slide': 'slides'},
        'additional_source_roots': {'slide': 'uploads'},
        'lecture_ranges': {doc_id: [[1, 2, 'Lecture 2'], [3, 4, 'Lecture 3']]},
    }
    with pymupdf.open() as doc:
        for line in ('First', 'Second', 'Third', '', 'Unnumbered'):
            page = doc.new_page()
            if line:
                page.insert_text((72, 72), line)
        doc.set_page_labels([{'startpage': 2, 'prefix': '', 'style': 'r', 'firstpagenum': 1}])
        doc.save(slides / 'deck.pdf')
    db = tmp_path / 'chunks.sqlite'
    ingest_course(config, tmp_path, db)
    with sqlite3.connect(db) as conn:
        rows = [json.loads(s) for s, in conn.execute('SELECT payload FROM chunks ORDER BY ordinal')]
    assert [(r['page'], r['end_page'], r['chapter']) for r in rows] == [
        (1, 2, 'Lecture 2'), (3, 3, 'Lecture 3'), (4, 4, 'Lecture 3'), (5, 5, 'Lecture unconfirmed')]
    assert rows[0]['text'] == 'First\nSecond'
    assert rows[2]['text'] == ''
    assert rows[2]['printed_label'] == 'ii'
    assert all(r['doc_id'] == doc_id for r in rows)


def test_multiline_timeline_footer_is_not_a_printed_label(tmp_path):
    from compre_copilot.ingest import pdf_pages

    path = tmp_path / 'timeline.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((42, 750), '36\n2009+\nTimeline')
        doc.save(path)
    result, = pdf_pages(path, slide=True)
    assert result.label is None
    assert '36' in result.lines


def test_tiny_slides_merge_across_unknown_lecture_but_stop_at_title(tmp_path):
    from compre_copilot.ingest import document_chunks
    path = tmp_path/'deck.pdf'
    with pymupdf.open() as doc:
        for text in ('Introduction\nChapter 1 (TB)', 'Overview','Chapter 2 (TB)','Recap'):
            doc.new_page().insert_text((72,72),text)
        doc.save(path)
    rows=list(document_chunks(path,tmp_path,'slide',[[1,1,'Lecture 1']]))
    assert [(r.section_anchor,r.page,r.end_page,r.anchor_page) for r in rows]==[
        ('Chapter 1',1,2,1),('Chapter 2',3,4,3)]
    assert rows[0].lecture is None
    assert [p['lecture'] for p in rows[0].pages]==['Lecture 1',None]
