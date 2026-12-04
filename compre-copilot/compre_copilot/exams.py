"""Locate numbered questions and retain offsets into the original page chunks."""
from dataclasses import dataclass, field
import re

NUMBER = re.compile(r'^\s*(?:Q(?:uestion)?\s*)?(\d{1,3})([.)])(?:\s+|$)(.*)', re.I)
SECTION = re.compile(r'^(?:Section\s+)?([IVX]+)[.)](?:\s+|$)', re.I)
BOOK = re.compile(r'\b(open|closed)[ -]?book\b', re.I)
PART = re.compile(r'\bpart\s*[-–:]?\s*([A-Z])\b', re.I)
DEFAULT = re.compile(r'(?:each|every|all)\s+questions?\s+(?:carr(?:y|ies)|worth)\s+(one|\d+(?:\.\d+)?)\s+marks?', re.I)
NUM = r'\d+(?:\.\d+)?'
TOTAL = re.compile(r'\(\s*' + NUM + r'(?:\s*[+x×*]\s*' + NUM + r')+\s*=\s*(' + NUM + r')\s*(?:M|marks?)?\s*\)', re.I)
RUBRIC = re.compile(r'\(\s*(' + NUM + r'(?:\s*\+\s*' + NUM + r')*)\s*\)\s*$')
SUFFIX = re.compile(r'(?<![\w.])(' + NUM + r')\s*(?:M\b|marks?\s*$)')
SUB = re.compile(r'(?:^|(?<=\s))\(?([a-zA-Z])\)(?=\s|[A-Z])|^([A-Z])\.\s+')
ANSWER = re.compile(r'\b(?:answer|solution)\s*:', re.I)


@dataclass
class Question:
    doc_id: str
    year: int | None
    section: str
    number: int
    book: str | None
    default_marks: float | None
    choices: bool
    lines: list = field(default_factory=list)
    flags: list = field(default_factory=list)


def parse_paper(pages):
    issues, questions = [], []
    doc = pages[0]['doc_id']
    year_match = re.search(r'\b((?:19|20)\d{2})\s*[-–]\s*\d{2,4}\b', pages[0]['text'][:500])
    if not year_match:
        year_match = re.search(r'(?<!\d)((?:19|20)\d{2})(?!\d)', doc)
    year = int(year_match[1]) if year_match else None
    part, section, book, default, choices = '', '', None, None, False
    current = None
    expected = 1
    for page in pages:
        text = page['text']
        pg = page['page']
        # Answer grids sometimes repeat every question number.
        text = re.split(r'(?im)^\s*answer sheet\s*:?\s*$', text, maxsplit=1)[0]
        lines = [(m.start(), m.group()) for m in re.finditer(r'[^\n]+', text)]
        for offset, line in lines:
            line = line.strip()
            if re.search(r'\b(?:comprehensive examination|examination paper)\b', line, re.I):
                current, expected, default, choices, section = None, 1, None, False, ''
                part, book = '', None
            if current is None:
                if len(PART.findall(line)) == 1 and (p := PART.search(line)):
                    part = p[1].upper()
                if len(BOOK.findall(line)) == 1 and (b := BOOK.search(line)):
                    book = b[1].lower()
            if re.search(r'(?i)^read the instructions', line):
                start = re.search(r'(?im)^\s*1\.\s+Must write', text)
                if start:
                    later = re.search(r'(?m)^\s*1\.(?:\s|$)', text[start.end():])
                    if later:
                        skip_until = start.end() + later.start()
                        # Discard numbered administrative instructions, retaining the exam heading.
                        for idx, (pos, raw) in enumerate(lines):
                            if start.start() <= pos < skip_until and not re.match(r'^Part\b', raw, re.I):
                                lines[idx] = (pos, '')
                continue
            if re.match(r'^\*+|^THE END\b', line, re.I):
                current = None
                continue
            sec = SECTION.match(line)
            if sec and (current is None or sec[1].upper() == 'II' and 'identify' in line.lower()):
                section, expected, current, default, choices = sec[1].upper(), 1, None, None, False
            if current is None:
                if (rubric := DEFAULT.search(line)):
                    default = 1. if rubric[1].lower() == 'one' else float(rubric[1])
                if 'most appropriate' in line.lower() or 'multiple choice' in line.lower():
                    choices = True
                if (split := re.search(r'\((\d+)\s*[x×]\s*(' + NUM + r')\s*=\s*(' + NUM + r')\)', line, re.I)):
                    if int(split[1]) * float(split[2]) == float(split[3]):
                        default = float(split[2])
            m = NUMBER.match(line)
            nested = current and 'crossword' in current.lines[0][2].lower()
            if m and int(m[1]) == expected and not nested:
                current = Question(doc, year, ' '.join(filter(None, [part, section])), expected, book, default, choices)
                questions.append(current)
                expected += 1
            elif m and not nested and not (current and re.match(r'^\d+\)\s*$', line)):
                issues.append((doc, pg, f'Unexpected number {m[1]}, expected {expected}'))
                if current:
                    current.flags.append('numbering needs review')
            if current and line and not re.match(r'^PART [AB] (?:Closed|Open) Book Set|^rDNA Technology BIO F311$|^\d+$', line, re.I):
                current.lines.append((pg, offset, line))
    if not questions:
        issues.append((doc, pages[0]['page'], 'No numbered questions detected'))
    return questions, issues


def question_details(q):
    """Separate alphabetic subparts, preserving source offsets and marking ambiguity."""
    parts, lines, explicit, rubric, suffix = [], [], [], [], []
    in_answer = False
    for page, offset, raw in q.lines:
        prompt = ANSWER.split(raw, maxsplit=1)[0]
        matches = []
        if not q.choices:
            for m in SUB.finditer(prompt):
                letter = (m[1] or m[2]).lower()
                if ord(letter) == ord('a') + len(parts) + len(matches):
                    matches.append(m)
        if matches:
            in_answer = False
        if not in_answer:
            spans = [(m.start(), (m[1] or m[2]).lower()) for m in matches]
            pos = 0
            for end, label in spans + [(len(prompt), None)]:
                snippet = prompt[pos:end]
                if snippet.strip():
                    ref = [page, offset + pos, offset + end]
                    lines.append((ref, snippet))
                    if parts:
                        parts[-1]['spans'].append(ref)
                if label:
                    parts.append({'label': label, 'spans': []})
                pos = end
            if total := TOTAL.search(prompt):
                explicit.append(float(total[1]))
            elif r := RUBRIC.search(prompt):
                rubric.append(sum(map(float, re.findall(NUM, r[1]))))
            else:
                suffix.extend(float(m[1]) for m in SUFFIX.finditer(prompt))
        if ANSWER.search(raw):
            in_answer = True
    marks = q.default_marks
    if marks is None:
        if len(explicit) == 1:
            marks = explicit[0]
        elif not explicit and rubric and not suffix:
            marks = sum(rubric)
        elif not explicit and not rubric and suffix:
            marks = sum(suffix)
    if marks is None:
        q.flags.append('marks need review')
    if not lines or not any(re.search(r'[A-Za-z]{2}', s) for _, s in lines):
        q.flags.append('no prompt text')
    return lines, parts, marks
