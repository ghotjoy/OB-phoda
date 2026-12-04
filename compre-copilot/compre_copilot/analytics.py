"""Phase 2 exam parsing, taxonomy and marks-based reporting, entirely offline."""
import csv
import json
import logging
import re
import sqlite3
from collections import Counter
from contextlib import closing
from itertools import groupby
from pathlib import Path
from tempfile import mkdtemp

import typer
import yaml
from reportlab.lib.pagesizes import landscape, A4
from reportlab.pdfgen.canvas import Canvas

from .exams import parse_paper, question_details
from .ingest import ROOT
from .topics import Mapper, taxonomy


def write_csv(folder, name, fields, rows):
    with (folder / name).open('x', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        writer.writerows(rows)


def charts(folder, charts_data):
    pdf = Canvas(str(folder / 'charts.pdf'), pagesize=landscape(A4))
    for title, values in charts_data:
        pdf.setFont('Helvetica-Bold', 15)
        pdf.drawString(35, 550, title)
        if not values:
            pdf.drawString(35, 500, 'No contributing exam records.')
        for i, (label, value) in enumerate(values[:15]):
            y = 510 - 29*i
            pdf.setFont('Helvetica', 8)
            pdf.drawString(35, y, label[:88])
            pdf.setFillColorRGB(.17,.42,.50)
            width = 285 * value / max(v for _,v in values) if value else 0
            pdf.rect(438, y-2, width, 10, fill=1, stroke=0)
            pdf.setFillColorRGB(0,0,0)
            pdf.drawString(445+width, y, f'{value:.2f}')
        pdf.showPage()
    pdf.save()


def analyze(course, *, plan_only=False):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', course):
        raise ValueError('Invalid course ID')
    config = yaml.safe_load((ROOT / 'configs' / f'{course}.yaml').read_text())
    db = ROOT / '.state' / course / 'chunks.sqlite'
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as conn:
        chunks = [json.loads(p) for p, in conn.execute('SELECT payload FROM chunks ORDER BY doc_id,ordinal')]
    if 'exam_analytics' in config:
        from .exam_analysis import run
        return run(ROOT, course, config, chunks, taxonomy(chunks, ROOT / config['data_dir']), plan_only=plan_only)
    directory = ROOT / 'reports' / course
    directory.mkdir(parents=True, exist_ok=True)
    out = Path(mkdtemp(prefix='phase2-', dir=directory))
    topics = taxonomy(chunks, ROOT / config['data_dir'])
    mapper = Mapper(topics)
    write_csv(out,'taxonomy.csv',['topic','chapter_or_module','doc_id','page','textbook_chapters'],
              ((t,c,d,p,'; '.join(ch)) for t,(c,_,d,p,ch) in topics.items()))
    with (out/'chunk_topics.jsonl').open('x') as f:
        for r in chunks:
            labels = mapper.map(r['heading']+' '+r['text'])
            f.write(json.dumps({k:r[k] for k in ('doc_id','page','content_hash')} |
                               {'topics':labels, 'needs_review':not labels})+'\n')

    weights, chapters, trends, books = Counter(), Counter(), Counter(), Counter()
    book_counts, frequency = Counter(), Counter()
    issues, docs, records = [], [], []
    for doc,pages in groupby((r for r in chunks if r['doc_type']=='pyq'),key=lambda r:r['doc_id']):
        qs, problems = parse_paper(list(pages))
        issues.extend(problems)
        success = 0
        for q in qs:
            lines, parts, marks = question_details(q)
            text = ' '.join(s for _,s in lines)
            labels = mapper.map(text)
            for part in parts:
                spans = {tuple(span) for span in part['spans']}
                part['topics'] = mapper.map(' '.join(s for ref,s in lines if tuple(ref) in spans))
            structural = bool(lines) and not any(flag in q.flags for flag in ('numbering needs review','no prompt text'))
            success += structural
            book = q.book or 'unknown'
            if structural:
                book_counts[book] += 1
                if marks is not None:
                    books[book] += marks
                for item in labels:
                    name = item['topic']
                    frequency[q.year, name] += 1
                    if marks is not None:
                        share = marks / len(labels)
                        weights[name] += share
                        chapter_refs = topics[name][4] or ['No textbook chapter specified']
                        for chapter in chapter_refs:
                            chapters[chapter] += share / len(chapter_refs)
                        trends[q.year, name] += share
            if not labels:
                q.flags.append('no topic match')
            for flag in q.flags:
                issues.append((doc, q.lines[0][0], f'Q{q.number}: {flag}'))
            records.append(dict(doc_id=doc, section=q.section, year=q.year, question=q.number,
                                book_tag=q.book, marks=marks, topics=labels, spans=[ref for ref,_ in lines],
                                subparts=parts, flags=q.flags, parsed=structural))
        docs.append((doc,len(qs),success,len(problems)))
    for issue in issues:
        logging.warning('%s p.%d: %s',*issue)
    with (out/'questions.jsonl').open('x') as f:
        for row in records:
            f.write(json.dumps(row)+'\n')
    write_csv(out,'parse.csv',['doc_id','detected','structurally_parsed','boundary_warnings'],docs)
    write_csv(out,'review.csv',['doc_id','page','reason'],issues)
    write_csv(out,'topic_weightage.csv',['topic','allocated_marks'],weights.most_common())
    write_csv(out,'chapter_weightage.csv',['textbook_chapter','allocated_marks'],chapters.most_common())
    write_csv(out,'trends.csv',['year','topic','question_count','allocated_marks'],
              ((y,t,n,trends[y,t]) for (y,t),n in sorted(frequency.items(),key=lambda i:(str(i[0][0]),i[0][1]))))
    repeated = [(t,sorted(y for y,k in frequency if k==t and y is not None)) for t in topics]
    write_csv(out,'repeated_topics.csv',['topic','distinct_years','years'],
              ((t,len(ys),','.join(map(str,ys))) for t,ys in repeated if len(ys)>1))
    write_csv(out,'book_split.csv',['book_tag','questions','known_marks'],
              ((b,n,books[b]) for b,n in book_counts.items()))
    charts(out,[('Marks allocated by topic',weights.most_common()),('Marks allocated by textbook chapter',chapters.most_common()),
                ('Questions by book policy',book_counts.most_common())])
    print(out)
    print(f'{len(records)} questions; {sum(r["parsed"] for r in records)} structurally parsed; '
          f'{sum(bool(r["topics"]) for r in records)} mapped; {sum(len(r["subparts"]) for r in records)} subparts')
    print(f'{sum(weights.values()):g} mapped marks of {sum(books.values()):g} parsed marks')
    for topic,weight in weights.most_common(10):
        print(f'{weight:8.2f}  {topic}')
    return out


def main(course: str = typer.Option(..., '--course'), plan_only: bool = typer.Option(False, '--plan-only')):
    analyze(course, plan_only=plan_only)


if __name__ == '__main__':
    typer.run(main)
