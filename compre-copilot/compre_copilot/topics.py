"""Derive a local topic vocabulary and expose the lexical evidence for each assignment."""
import math
import re
from collections import Counter
from pathlib import Path

import pymupdf

STOP = set('that which these what with from into using about chapter other introduction the for and how are this each where when who was have can give below their two one types based process different method methods basic why will following explain identify answer you your used uses learning objective topics covered'.split())


def words(s):
    terms = re.findall(r'[a-z][a-z0-9-]+', s.lower())
    return [t.rstrip('s') if len(t) > 4 else t for t in terms if len(t) > 2 and t not in STOP]


def clean(s):
    return ' '.join((s or '').split())


def taxonomy(chunks, source):
    topics = {}
    for doc in sorted({r['doc_id'] for r in chunks if r['doc_type'] == 'handout'}):
        path = source / doc
        if path.suffix.lower() != '.pdf':
            continue
        with pymupdf.open(path) as pdf:
            chapter = Path(doc).stem
            columns = None
            for page in pdf:
                for table in page.find_tables().tables:
                    for row in table.extract():
                        cells = [clean(cell) for cell in row]
                        if any('learning objective' == s.lower() for s in cells):
                            columns = (next(i for i,s in enumerate(cells) if s.lower() == 'learning objective'),
                                       next((i for i,s in enumerate(cells) if s.lower().startswith('topics')), None))
                        elif re.match(r'module\s+\d+', cells[0], re.I):
                            chapter = cells[0]
                        elif columns and re.fullmatch(r'\d+(?:[-–]\d+)?',cells[0]):
                            title = cells[columns[0]]
                            desc = cells[columns[1]] if columns[1] is not None else ''
                            if title:
                                references = ' '.join(cells[max(columns[0], columns[1] or 0)+1:])
                                match = re.search(r'\bT1[:,]?\s*Chapters?\s+(\d+(?:\s*(?:and|&)\s*\d+)*)', references, re.I)
                                chapters = [f'Chapter {n}' for n in re.findall(r'\d+', match[1])] if match else []
                                topics[title] = (chapter, desc, doc, page.number+1, chapters)
    if topics:
        return topics
    # Use document outline headings where present; otherwise the handout title.
    for r in chunks:
        if r['doc_type'] == 'textbook' and ' > ' in r['heading']:
            name = r['heading'].split(' > ')[1]
            topics.setdefault(name, (r['chapter'], name, r['doc_id'], r['page'], [r['chapter']]))
        elif r['doc_type'] in {'handout', 'slide'} and r['page'] == 1:
            title = next((s for s in r['text'].splitlines()[:8] if re.search(r'(cheatsheet|refresher)\s*:', s, re.I)),r['heading'])
            topics.setdefault(title, (r['chapter'], Path(r['doc_id']).stem.replace('-', ' '), r['doc_id'], 1, []))
    return topics


class Mapper:
    def __init__(self, topics):
        self.topics = topics
        self.vocab = {title:set(words(title + ' ' + desc)) for title, (_,desc,*_) in topics.items()}
        df = Counter(t for vocab in self.vocab.values() for t in vocab)
        self.idf = {t: 1 + math.log((1 + len(topics))/(1+n)) for t,n in df.items()}

    def map(self, text):
        tokens = set(words(text))
        scores = []
        for name, vocab in self.vocab.items():
            shared = tokens & vocab
            if not shared:
                continue
            strength = sum(self.idf[t] for t in shared) / math.sqrt(max(1, len(vocab)))
            if not (shared & set(words(name))) and len(shared) < 2:
                continue
            scores.append((strength, name))
        scores.sort(key=lambda pair:(-pair[0],pair[1]))
        return [{'topic':name, 'confidence':round(score/(score+1),4)} for score,name in scores[:3]
                if score >= scores[0][0] * .7]
