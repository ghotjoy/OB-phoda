import csv
import json

import pymupdf
import pytest

from compre_copilot.classification import validate_candidates
from compre_copilot.exam_analysis import require_chapters, run
from compre_copilot.ingest import ROOT
from compre_copilot.topics import taxonomy
import yaml


def test_bio_handout_maps_every_topic_to_a_chapter():
    config = yaml.safe_load((ROOT/'configs/bio_f311.yaml').read_text())
    source = ROOT/config['data_dir']
    files = list((source/'handout').glob('*.pdf'))
    if not files:
        pytest.skip('BIO handout is not installed')
    chunks = [dict(doc_id=p.relative_to(source).as_posix(), doc_type='handout') for p in files]
    from compre_copilot.exam_analysis import bind_chapters
    result = bind_chapters(taxonomy(chunks, source), config['exam_analytics'])
    assert len(result) == 14
    assert all(topic[4] for topic in result.values())
    assert result['Making libraries'][4] == ['Chapter 5']
    assert result['Screening libraries'][4] == ['Chapter 6']


def test_incomplete_map_fails_build():
    with pytest.raises(ValueError, match='Incomplete'):
        require_chapters({'Unbound': ('Module', '', 'handout', 1, [])})


def test_candidate_validation_rejects_duplicate():
    candidates = [{'topic':'X','confidence':.8,'applies':True}]*3
    with pytest.raises(ValueError,match='distinct'):
        validate_candidates({'candidates':candidates, 'needs_review':False}, ['X','Y','Z'])


def test_topic_marks_sum_to_assigned_total_in_exports(tmp_path, monkeypatch):
    # Deliberately small parser/classifier fixture for allocation and plot tests.
    settings = dict(chapter_references={}, topic_splits={}, expected_marks={2024:4})
    config = dict(exam_analytics=settings, providers={
        'embedding': {'backend':'fake','model':'test-vectors'},
        'llm': {'backend':'fake','model':'test-labels'},
        'confidence_threshold':1, 'max_retries':1,'min_interval_seconds':0})
    chunks = [dict(doc_id='exam-2024.pdf', doc_type='pyq', page=1, heading='Part B',
                   content_hash='fixture', text='Part B OPEN BOOK\nEach question carries 4 marks.\n1. Compare red and blue.')]
    topics = {c:('Module',c,'outline',1,[c]) for c in ['Red','Blue','Green']}
    candidates = [{'topic':name,'confidence':conf,'applies':use} for name,conf,use in
                  [('Red',.75,True),('Blue',.25,True),('Green',.1,False)]]
    monkeypatch.setattr('compre_copilot.providers.Fake.complete',
                        lambda *args: {'candidates':candidates,'needs_review':False})
    folder = run(tmp_path,'fixture',config,chunks,topics)
    with (folder/'topic_weightage.csv').open() as handle:
        weights = {r['topic']:float(r['allocated_marks']) for r in csv.DictReader(handle)}
    assert weights == {'Red':3,'Blue':1,'Green':0}
    assert sum(weights.values()) == json.loads((folder/'status.json').read_text())['assigned_marks'] == 4
    assert (folder/'year_topic_marks.png').is_file() and (folder/'repeated_topics.csv').is_file()
    with pymupdf.open(folder/'summary.pdf') as pdf:
        assert len(pdf)==5
        assert '75.0%' in pdf[1].get_text()
