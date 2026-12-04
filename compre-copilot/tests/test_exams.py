from compre_copilot.exams import parse_paper, question_details
from compre_copilot.topics import Mapper


def page(number, text):
    return {'page':number, 'doc_id':'exam-2024.pdf', 'text':text}


def test_answer_grid_and_options_are_excluded_from_subparts():
    q, issues = parse_paper([page(1, 'Part A CLOSED BOOK\nChoose the most appropriate answer.\nAll questions carry one mark.\n1. First?\na) red\nb) blue\n2. Second?\nAnswer Sheet:\n1.\nd')])
    assert not issues
    assert [(v.number,v.year,v.book) for v in q] == [(1,2024,'closed'),(2,2024,'closed')]
    lines, parts, marks = question_details(q[0])
    assert not parts and marks == 1
    assert lines[-1][1] == 'b) blue'


def test_cross_page_subparts_keep_citable_offsets_and_skip_key():
    pages = [page(1, 'Part B OPEN BOOK\n1. a) Explain.\n(2)\nAnswer: private grading notes'),
             page(2, 'b) Compare.\n(3)')]
    qs, issues = parse_paper(pages)
    assert not issues
    lines, parts, marks = question_details(qs[0])
    assert marks == 5 and [p['label'] for p in parts] == ['a','b']
    for (pg, start, end), snippet in lines:
        assert pages[pg-1]['text'][start:end] == snippet
        assert 'grading' not in snippet


def test_missing_number_or_absent_questions_triggers_review():
    qs, issues = parse_paper([page(1,'1. First?\n3. Missing marker')])
    assert issues and qs[0].flags
    assert parse_paper([page(1,'Unsupported paper layout')])[1]


def test_no_topic_evidence_and_tied_assignments():
    m = Mapper({'Linear algebra':('I','matrices','notes',1),
                'Polynomial algebra':('II','coefficients','notes',2)})
    assert m.map('xyz') == []
    labels = m.map('algebra')
    assert len(labels) == 2 and all(0 < r['confidence'] <= 1 for r in labels)
