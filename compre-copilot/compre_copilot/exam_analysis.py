"""Audit exam marks and publish taxonomy-constrained question analytics."""
import json
import math
import sqlite3
from contextlib import closing
from collections import Counter
from itertools import groupby
from pathlib import Path
from tempfile import mkdtemp


from .label_plan import LabelPlan
from .exam_report import render
from .exams import parse_paper, question_details


def require_chapters(topics):
    missing = [name for name, entry in topics.items() if not entry[4] or not all(entry[4])]
    if not topics or missing:
        raise ValueError(f'Incomplete topic-to-chapter mapping: {missing}')


def bind_chapters(topics, settings):
    topics = dict(topics)
    for name, ref in settings['chapter_references'].items():
        module, desc, doc, page, _ = topics[name]
        topics[name] = (module, desc, doc, page, [ref])
    for old, replacements in settings['topic_splits'].items():
        module, _, doc, page, refs = topics.pop(old)
        if set(refs) != set(replacements.values()):
            raise ValueError(f'Chapter split disagrees with the handout for {old}')
        for name, ref in replacements.items():
            topics[name] = (module, name, doc, page, [ref])
    require_chapters(topics)
    return topics


def allocate(marks, candidates):
    chosen = [r for r in candidates if r['applies'] and r['confidence'] > 0]
    total = sum(r['confidence'] for r in chosen)
    return {r['topic']:marks*r['confidence']/total for r in chosen}


def exam_records(chunks, settings):
    records, parse_rows, failures = [], [], []
    for doc, pages in groupby((r for r in chunks if r['doc_type']=='pyq'), key=lambda r:r['doc_id']):
        pages = list(pages)
        evidence = settings.get('policy_evidence', {}).get(doc)
        if evidence:
            body = ' '.join(next(r['text'] for r in pages if r['page']==evidence['page']).split())
            if evidence['quote'].casefold() not in body.casefold():
                raise ValueError(f'Book policy evidence missing in {doc}')
        qs, issues = parse_paper(pages)
        failures.extend(issues)
        parsed = 0
        for q in qs:
            lines, parts, marks = question_details(q)
            text = ' '.join(s for _,s in lines)
            by_span = {tuple(ref): snippet for ref, snippet in lines}
            for part in parts:
                part['text'] = ' '.join(by_span[tuple(ref)] for ref in part['spans'])
            ok = bool(lines) and not {'no prompt text','numbering needs review'}.intersection(q.flags)
            parsed += ok
            book = q.book or (evidence['policy'] if evidence else 'unknown')
            records.append(dict(doc_id=doc, page=q.lines[0][0], year=q.year, section=q.section, question=q.number,
                                question_text=text, marks=marks, book_tag=book, parsed=ok,
                                policy_source=evidence if evidence and not q.book else ('exam header' if q.book else None),
                                spans=[ref for ref,_ in lines], subparts=parts, flags=list(q.flags)))
        parse_rows.append((doc,len(qs),parsed,len(issues)))
    totals = Counter()
    for r in records:
        if r['parsed'] and r['marks'] is not None:
            totals[r['year']] += r['marks']
    expected = settings.get('expected_marks')
    if expected and dict(totals) != expected:
        raise ValueError(f'Exam marks regression: observed {dict(totals)}, expected {expected}')
    return records, totals, parse_rows, failures


def store_parsed_questions(database, records):
    """Provide question text and page offsets to retrieval independently of label availability."""
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS questions (doc_id TEXT, section TEXT, number INTEGER, payload TEXT, PRIMARY KEY(doc_id, section, number))")
        conn.execute("DELETE FROM questions")
        conn.executemany("INSERT INTO questions VALUES (?, ?, ?, ?)",
                         ((r['doc_id'], r['section'], r['question'], json.dumps(r)) for r in records if r['parsed']))


def run(root, course, config, chunks, topics, *, plan_only=False):
    from .analytics import write_csv
    settings = config['exam_analytics']
    topics = bind_chapters(topics, settings)
    records, totals, parse_rows, failures = exam_records(chunks, settings)
    store_parsed_questions(root/'.state'/course/'parsed.sqlite', records)
    years = sorted(totals)
    weights, trends, policy, chapters, books, frequency = (Counter() for _ in range(6))
    attributed = Counter()
    pending = 0
    # Physical PYQ pages are parser inputs. The searchable exam records are questions.
    source_chunks = [r for r in chunks if r['doc_type'] != 'pyq']
    texts = [r['text'] for r in source_chunks] + [r['question_text'] for r in records]
    texts.extend(part['text'] for r in records for part in r['subparts'])
    plan = LabelPlan(root/'.state'/course, config['providers'], topics)
    plan.prepare(texts)
    if plan_only:
        return plan.state/'label_plan.json'
    plan.execute()

    for r in records:
        candidates, reason, r['label_source'] = plan.labels[r['question_text']]
        pending += not candidates
        shares = {}
        if reason:
            r['flags'].append(reason)
        elif r['parsed'] and r['marks'] is not None:
            shares = allocate(r['marks'], candidates)
            if not shares:
                r['flags'].append('no supported topic')
        for part in r['subparts']:
            part_candidates, part_reason, part['label_source'] = plan.labels[part['text']]
            part['candidates'] = part_candidates
            part['topics'] = [] if part_reason else [c for c in part_candidates if c['applies']]
            part['review_reason'] = part_reason
        r['candidates'] = candidates
        r['topics'] = [c for c in candidates if c['topic'] in shares]
        r['allocated_marks'] = shares
        b = r['book_tag']
        if r['parsed'] and r['marks'] is not None:
            books[b] += r['marks']
        for name, marks in shares.items():
            source = r['label_source']
            attributed[name, source['method'], source['provider'], source['model']] += marks
            weights[name] += marks
            trends[r['year'],name] += marks
            frequency[r['year'],name] += 1
            policy[name,b] += marks
            for ref in topics[name][4]:
                chapters[ref] += marks/len(topics[name][4])
    assigned=sum(r['marks'] for r in records if r['allocated_marks'])
    if not math.isclose(sum(weights.values()),assigned,abs_tol=1e-8):
        raise ValueError('Topic marks do not reconcile to the assigned total')
    directory=root/'reports'/course
    directory.mkdir(parents=True,exist_ok=True)
    out=Path(mkdtemp(prefix='analytics-',dir=directory))
    def export(name, fields, rows):
        write_csv(out, name+'.csv', fields.split(','), rows)
    def metric(value):
        return None if pending else value
    export('taxonomy','topic,chapter_or_module,doc_id,page,textbook_chapters',
           ((t,c,d,p,'; '.join(ch)) for t,(c,_,d,p,ch) in topics.items()))
    export('parse','doc_id,detected,structurally_parsed,boundary_warnings',parse_rows)
    export('book_split','book_tag,questions,marks',
           ((b,sum(r['parsed'] and r['book_tag']==b for r in records),books[b]) for b in ('open','closed','unknown')))
    export('year_totals','year,marks',sorted(totals.items()))
    review=[(r['doc_id'],r['page'],r['question'],r['marks'],r['question_text'],
             json.dumps([c['topic'] for c in r['candidates']]), json.dumps([c['confidence'] for c in r['candidates']]),
             ' | '.join(r['flags']), r['label_source']['provider'],r['label_source']['model'],r['label_source']['method']) for r in records if r['flags']]
    review.extend((doc,page,None,None,'','[]','[]',why,None,None,'parse failure') for doc,page,why in failures)
    export('review','doc_id,page,question_no,marks,question_text,top3_topics,scores,reason,provider,model,method',review)
    with (out/'questions.jsonl').open('x') as f:
        for r in records:
            f.write(json.dumps(r)+'\n')
    with (out/'chunk_topics.jsonl').open('x') as f:
        for r in source_chunks:
            labels, reason, source = plan.labels[r['text']]
            f.write(json.dumps({k:r[k] for k in ('doc_id','page','content_hash')} |
                               {'topics':[c for c in labels if c['applies'] and not reason],
                                'candidates':labels,'needs_review':bool(reason),'label_source':source})+'\n')
    ordered=sorted(topics,key=lambda t:(-weights[t],t))
    total=sum(totals.values())
    cumulative=0.
    pareto=[]
    for t in ordered:
        cumulative+=weights[t]
        pareto.append((t,metric(weights[t]),metric(100*weights[t]/total),metric(100*cumulative/total)))
    export('pareto','topic,allocated_marks,percent_total,cumulative_percent_total',pareto)
    export('topic_marks_by_model','topic,method,provider,model,allocated_marks',
           ((*key,metric(value)) for key,value in sorted(attributed.items())))
    export('topic_weightage','topic,allocated_marks',((t,metric(weights[t])) for t in ordered))
    export('chapter_weightage','textbook_chapter,allocated_marks',((c,metric(chapters[c])) for c in sorted({c for v in topics.values() for c in v[4]})))
    export('trends','year,topic,question_count,allocated_marks',((y,t,metric(frequency[y,t]),metric(trends[y,t])) for y in years for t in ordered))
    export('year_topic_marks','topic,'+','.join(map(str,years)),((t,*(metric(trends[y,t]) for y in years)) for t in ordered))
    recur=[]
    for t in ordered:
        found=[y for y in years if frequency[y,t]]
        recur.append((t,metric(len(found)),len(years),metric(max(found,default=None)),metric(','.join(map(str,found)))))
    fields='topic,years_asked,total_years,last_year_asked,years'
    export('recurrence',fields,recur)
    export('repeated_topics',fields,(r for r in recur if r[1] is not None and r[1]>1))
    export('topic_book_split','topic,open_marks,closed_marks,unknown_marks',((t,*(metric(policy[t,b]) for b in ('open','closed','unknown'))) for t in ordered))
    render(out,topics,years,weights,trends,frequency,policy,books,total,pending)
    summary=dict(questions=len(records),total_marks=total,pending=pending,
                 completed=len(records)-pending,assigned_marks=metric(assigned),
                 review_rows=len(review),classification_plan=plan.summary,
                 review_semantics='Pending classifications have empty candidates. Topic aggregates are withheld while any classification is pending.')
    (out/'status.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(out)
    print(json.dumps(summary))
    return out
