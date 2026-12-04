"""Build a local, page-addressable source store from a course configuration."""
import hashlib
import json
import logging
import posixpath
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf
import typer
import yaml

ROOT = Path(__file__).resolve().parents[1]
LOG = logging.getLogger(__name__)


@dataclass
class Page:
    number: int
    label: str | None
    lines: list[str]
    headings: list[tuple[int, str]]
    native_text: bool = True
    ocr: str | None = None


def pdf_pages(path, *, slide=False):
    with pymupdf.open(path) as doc:
        by_page = {}
        for level, title, number in doc.get_toc():
            by_page.setdefault(number, []).append((level, title.strip()))
        first_label = min((r['startpage'] for r in doc.get_page_labels()), default=len(doc))
        for page in doc:
            text = page.get_text()
            native = bool(text.strip())
            ocr_status = None
            if len(re.sub(r'\s', '', text)) < 20 and page.get_image_info():
                try:
                    ocr_status = 'attempted'
                    ocr = page.get_textpage_ocr(language='eng', dpi=240, full=True)
                    candidate = page.get_text(textpage=ocr)
                    if len(candidate.strip()) > len(text.strip()):
                        text = candidate
                        ocr_status = 'used'
                except RuntimeError as exc:
                    ocr_status = 'failed'
                    LOG.warning("%s p.%d OCR failed: %s", path.name, page.number + 1, exc)
            label = (page.get_label() or None) if page.number >= first_label else None
            if label is None:
                # Accept a solitary page numeral in a running header or footer.
                candidates = set()
                for x0, y0, x1, y1, block, *_ in page.get_text('blocks'):
                    if y1 < page.rect.height * .13 or y0 > page.rect.height * .85:
                        if slide and len(block.strip().splitlines()) != 1:
                            continue
                        candidates.update(re.findall(r'^\s*(\d{1,4}|[ivxlcdm]{1,8})\s*$', block, re.M))
                if len(candidates) == 1:
                    label = candidates.pop()
            yield Page(page.number + 1, label, text.splitlines(), by_page.get(page.number + 1, []), native, ocr_status)


def pptx_pages(path):
    with ZipFile(path) as deck:
        rels = ET.fromstring(deck.read('ppt/_rels/presentation.xml.rels'))
        targets = {r.attrib['Id']: r.attrib['Target'] for r in rels}
        pres = ET.fromstring(deck.read('ppt/presentation.xml'))
        ns = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
        for number, slide in enumerate(pres.findall('./{*}sldIdLst/{*}sldId'), 1):
            target = targets[slide.attrib[ns + 'id']]
            member = posixpath.normpath(posixpath.join('ppt', target)).lstrip('/')
            xml = ET.fromstring(deck.read(member))
            lines = [''.join(t.text or '' for t in p.iterfind('.//{*}t'))
                     for p in xml.iterfind('.//{*}p')]
            yield Page(number, None, lines, [])


@dataclass
class Chunk:
    doc_id: str
    doc_type: str
    chapter: str
    page: int
    end_page: int
    printed_label: str | None
    heading: str
    text: str
    content_hash: str
    year: int | None = None
    marks: float | None = None
    section: str | None = None
    book_tag: str | None = None
    question: str | None = None
    subpart: str | None = None


@dataclass(kw_only=True)
class SlideChunk(Chunk):
    section_anchor: str | None
    anchor_page: int | None
    lecture: str | None
    pages: list[dict]


def windows(text):
    # Approximate 300–500 English tokens with 300-word windows and 35-word overlap.
    words = text.split()
    for start in range(0, len(words), 265):
        yield ' '.join(words[start:start + 300])
        if start + 300 >= len(words):
            break


def sections(page, hierarchy):
    # PDF outlines can have multiple destinations on one page. Apply each
    # destination at its matching line so the opening continuation keeps its heading.
    pending = list(page.headings)
    lines = []

    def normalize(s):
        return re.sub(r'\W+', '', s).casefold()

    for i, line in enumerate(page.lines):
        matching = next(((level, title) for level, title in pending
                         if normalize(title) in {normalize(line), normalize(' '.join(page.lines[i:i+2]))}), None)
        if matching:
            if lines:
                yield hierarchy.copy(), '\n'.join(lines)
                lines = []
            level, title = matching
            hierarchy[level-1:] = [title]
            pending.remove(matching)
        lines.append(line)
    if lines:
        yield hierarchy.copy(), '\n'.join(lines)
    for level, title in pending:
        # Some PDFs split a heading over multiple text runs. Carry it forward.
        if (level, title) == page.headings[-1]:
            hierarchy[level-1:] = [title]


def document_chunks(path, root, kind, lecture_ranges=None):
    pages = pptx_pages(path) if path.suffix.lower() == '.pptx' else pdf_pages(path, slide=kind == 'slide')
    hierarchy = []
    pending = None
    anchor = None
    anchor_page = None
    for p in pages:
        clean = [line.strip() for line in p.lines if line.strip()]
        if not clean:
            LOG.warning("%s p.%d has no readable text", path.name, p.number)
            if kind == 'slide':
                if pending:
                    yield pending
                    pending = None
                # Retain the physical citation for a slide with no extractable words.
                clean = ['']
            else:
                continue
        page_range = None
        if lecture_ranges is not None:
            page_range = next((entry for entry in lecture_ranges if entry[0] <= p.number <= entry[1]), None)
        groups = sections(p, hierarchy) if kind == 'textbook' else [([], '\n'.join(clean))]
        for headings, block in groups:
            if not block.strip() and kind != 'slide':
                continue
            parts = windows(block) if kind == 'textbook' else [block]
            for text in parts:
                chapter = headings[0] if headings else path.stem
                if lecture_ranges is not None:
                    chapter = page_range[2] if page_range else 'Lecture unconfirmed'
                title = ' > '.join(headings) or clean[0]
                chunk = Chunk(path.relative_to(root).as_posix(), kind, chapter,
                              p.number, p.number, p.label, title, text, '')
                if kind == 'slide':
                    marker = re.search(r'^chapter\s+(\d+)(?:\s*\(TB\)|\s*[-–]\s*[^\n]+)?\s*$', text, re.I | re.M)
                    if marker and len(clean) <= 10 and len(text.split()) < 50:
                        anchor = f'Chapter {marker[1]}'
                        anchor_page = p.number
                    lecture = page_range[2] if page_range else None
                    details = dict(page=p.number, words=len(text.split()), native_text=p.native_text,
                                   ocr=p.ocr, chars=len(text), lecture=lecture)
                    chunk = SlideChunk(**asdict(chunk), section_anchor=anchor, anchor_page=anchor_page,
                                       lecture=lecture, pages=[details])
                if pending:
                    if (kind == 'slide' and pending.anchor_page == chunk.anchor_page and pending.text and text
                            and len(pending.text.split()) < 12 and pending.end_page + 1 == p.number
                            and pending.printed_label == p.label):
                        pending.text += '\n' + text
                        pending.end_page = p.number
                        pending.pages.extend(chunk.pages)
                        if pending.lecture != chunk.lecture:
                            pending.lecture = None
                            pending.chapter = 'Lecture unconfirmed'
                        yield pending
                        pending = None
                        continue
                    yield pending
                pending = chunk
    if pending:
        yield pending


def ingest_course(config, root, database):
    source = root / config['data_dir']
    database.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute('CREATE TABLE IF NOT EXISTS chunks (doc_id TEXT, ordinal INTEGER, payload TEXT NOT NULL, PRIMARY KEY(doc_id, ordinal))')
        conn.execute('DELETE FROM chunks')
        for kind, folder in config['sources'].items():
            counts[kind] = 0
            roots = [source]
            extra = config.get('additional_source_roots', {}).get(kind)
            if extra:
                extra_root = root / extra
                if not (extra_root / folder).is_dir():
                    raise FileNotFoundError(extra_root / folder)
                roots.append(extra_root)
            elif config.get('course_id'):
                uploads = root / '.state' / config['course_id'] / 'uploads'
                if (uploads / folder).is_dir():
                    roots.append(uploads)
            seen = set()
            for base in roots:
                for path in sorted((base / folder).rglob('*')):
                    if path.suffix.lower() not in {'.pdf', '.pptx'} or not path.is_file():
                        continue
                    doc_id = path.relative_to(base).as_posix()
                    if doc_id in seen:
                        raise ValueError(f'Duplicate source ID: {doc_id}')
                    seen.add(doc_id)
                    ranges = config.get('lecture_ranges', {}).get(doc_id)
                    for n, chunk in enumerate(document_chunks(path, base, kind, ranges)):
                        chunk.content_hash = hashlib.sha256(chunk.text.encode()).hexdigest()
                        conn.execute('INSERT INTO chunks VALUES (?, ?, ?)',
                                     (chunk.doc_id, n, json.dumps(asdict(chunk), ensure_ascii=False)))
                        counts[kind] += 1
        if not any(counts.values()):
            raise ValueError(f'No readable course material under {source}')
    return counts


def main(course: str = typer.Option(..., '--course')):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', course):
        raise typer.BadParameter('Invalid course ID')
    config = yaml.safe_load((ROOT / 'configs' / f'{course}.yaml').read_text())
    database = ROOT / '.state' / course / 'chunks.sqlite'
    print(ingest_course(config, ROOT, database))


if __name__ == '__main__':
    typer.run(main)
