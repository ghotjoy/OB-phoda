# BIO F311 audit before slide ingestion

**Baseline verified: 652 stored chunks, 124 exam questions, 370 exam marks.** The earlier figure of 669 was the two-course total. This audit used the BIO F311 SQLite store in read-only mode, the original PDFs, and the BIO analytics export in `reports/bio_f311/phase2-r31o6kfm/`. The existing nine tests passed. No corpus, configuration, schema, or analytics rebuild was performed.

## 1. Document coverage

Page numbers below are physical PDF pages, starting at 1. A page counts as ingested if a chunk cites it. I also located each chunk’s whitespace-normalized text on its cited page, verified its SHA-256 hash, and checked the union of those text spans against every non-whitespace character extracted from each original page. All 652 hashes matched. Every extractable character in the ten indexed PDFs was covered. This measures text coverage; diagrams can contain additional information.

| Document | Type | Pages ingested / total | Chunks | Ingestion OCR pages¹ | Skipped pages or reason |
|---|---|---:|---:|---:|---|
| Revised BIO F311 Rec. DNA tech 01.08.26.pdf | handout | 2 / 2 | 2 | 0 | None |
| RDNAT TB Gene_Cloning_and_Manipulation_Second_Edition.pdf | textbook | 272 / 275 | 609 | 0 | Physical pp. 5, 7, 9 have no text, displayed images, or vector drawings |
| _Compre A-2021.pdf | pyq | 2 / 2 | 2 | 0 | None |
| _Compre B-2021.pdf | pyq | 2 / 2 | 2 | 0 | None |
| Compree_final_rDNA_PART_A_closed_book_wo_Ak.docx-2022.pdf | pyq | 12 / 12 | 12 | 0 | None |
| compree_Openbook_rDNA_setA_-2022.pdf | pyq | 9 / 9 | 9 | 0 | None |
| Compre_Part_A_Answer_key-2023.pdf | pyq | 5 / 5 | 5 | 0 | None |
| Compre_Part_B_Answer_key.docx-2023.pdf | pyq | 3 / 3 | 3 | 0 | None |
| Compre_final_question_paper24.pdf | pyq | 6 / 6 | 6 | 0 | None |
| Compre_question_paper25.pdf | pyq | 2 / 2 | 2 | 0 | None |
| **Indexed documents** | | **315 / 318** | **652** | **0** | **3 blank pages** |
| rec_postmids_260820_003620.pdf | slide upload | 0 / 400 | 0 | — | Entire attachment awaits ingestion |
| rec_premids_260820_003558.pdf | slide upload | 0 / 473 | 0 | — | Verified inside the replacement ZIP; awaits ingestion |

¹ The store does not record historical OCR events. These zeros are reconstructed from the current ingestion code and originals. No indexed page met its OCR trigger of fewer than 20 non-whitespace characters plus a displayed image, and all stored text matched native extraction. The textbook accounted for 609 chunks across 272 text-bearing pages because ingestion splits at headings and word windows within pages.

## 2. Counts and stored examples

Each example gives its physical page, a short excerpt, and the first 12 characters of the stored content hash. Line breaks are collapsed for readability.

| Type | Count | Examples |
|---|---:|---|
| Textbook | 609 | Howe, p. 2, “Gene Cloning and Manipulation Second Edition Christopher Howe” (`bcf8021d087e`); p. 3, “CAMBRIDGE UNIVERSITY PRESS” (`a53087ad00a5`); p. 4, “Contents Preface to first edition page vii” (`f07a3f12ebe3`) |
| PYQ | 41 | 2023 Part A key, p. 1, “PART A (CLOSED BOOK)” (`059199591673`); 2023 Part B key, p. 1, “PART B (OPEN BOOK)” (`b712d5b52a92`); 2024 paper, p. 1, “Part A CLOSED BOOK” (`448f51c5608c`) |
| Handout | 2 | Revised course handout, p. 1, “FIRST SEMESTER 2026-27 Course Handout (Part-II)” (`40179a3f7005`); p. 2, “16-18 Cloning: making recombinant DNA molecules” (`5ca81e46e8b9`). These are both stored chunks. |
| Slide | 0 | No stored samples. The uploaded PDFs are distinct from the indexed source files. |

The 41 PYQ chunks are exam pages. The 124 parsed questions are separate records with offsets into those pages.

## 3. Slide adapter, tests and lecture inventory

The configured source folder `data/bio_f311/slides/` contains only `.gitkeep`. Both decks were inspected as attachments. The pre-midterm PDF was read directly from the ZIP. Together the decks contain 873 physical pages. In `compre_copilot/ingest.py`, PDF slides go through `pdf_pages`; PPTX slides use presentation order. Both feed the slide chunker, which merges a pending slide under 12 words with its immediate successor. The merged chunk stores the physical page range and the first slide’s printed label. The current adapter falls back to the filename for the lecture field on PDF slides, so a compiled deck can appear as a single lecture.

The synthetic PPTX test verifies slide order and a merged citation spanning slides 1–2. The PDF handout test verifies printed labels. There is no real BIO PDF slide test, and no test of printed-sheet mapping or lecture boundaries in a compiled deck. The BIO YAML currently has 1 slide per printed page and offsets 0 and 0. The supplied documents do not establish that these are the intended print settings.

| Source | Confirmed lecture numbers | Coverage gaps |
|---|---|---|
| Post-midterm, 400 pages | **22**, explicitly labeled “Lecture - 22” on physical p. 26 | A native-text search of all 400 pages and read-only OCR of the 11 low-text image pages found no other explicit lecture number. Unnumbered end-of-lecture markers occur on pp. 25, 85, 115, 141, 162, 199, 208, 233, 289, 324, 349, 380 and 400. These establish some boundaries but cannot assign lecture numbers. |
| Pre-midterm, 473 pages | **2–8, 11 and 12**. Title pages for lectures 2–8 are pp. 1, 23, 49, 80, 116, 155 and 180, respectively. Both pp. 278 and 304 say “Lecture 11 and 12”. | 422 pages contain native text. Searched all 473 pages and checked 75 pages with in-memory OCR, including low-text image pages and possible lecture starts. No separate boundary between lectures 11 and 12 was confirmed. |

Against the handout’s lecture schedule of 1–40, **1, 9–10, 13–21 and 23–40 remain unconfirmed by number**. Unnumbered slides may cover these lectures. OCR during this inspection produced no stored slide chunks.

## 4. Exam book policy and marks reconciliation

| PYQ PDF | Policy from source | Evidence | Questions | Marks |
|---|---|---|---:|---:|
| _Compre A-2021.pdf | Unknown | Filename and p. 1 identify Part A. Neither page explicitly states the book policy. | 2 | 20 |
| _Compre B-2021.pdf | Unknown | Filename and p. 1 identify Part B. Neither page explicitly states the book policy. | 10 | 50 |
| Compree_final_rDNA_PART_A_closed_book_wo_Ak.docx-2022.pdf | Closed | The first page describes both parts, then identifies this paper as “Part A closed book (35 Marks Duration 90 mins)”. Filename and running headers agree. | 8 | 35 |
| compree_Openbook_rDNA_setA_-2022.pdf | Open | The first page identifies this paper as “Part B Open book (35 Marks Duration 90 mins)”. Filename and running headers agree. | 7 | 35 |
| Compre_Part_A_Answer_key-2023.pdf | Closed | Explicit Part A closed-book heading on p. 1 | 40 | 40 |
| Compre_Part_B_Answer_key.docx-2023.pdf | Open | Explicit Part B open-book heading on p. 1 | 3 | 40 |
| Compre_final_question_paper24.pdf | Mixed | Part A closed-book heading on p. 1, answer sheet on p. 4, Part B open-book heading on p. 5 | 40 closed + 8 open | 40 closed + 40 open |
| Compre_question_paper25.pdf | Open | Comprehensive examination heading on p. 1 explicitly says “OPEN BOOK” | 6 | 70 |

Summed by year from the saved question records, 2021 = 70, 2022 = 70, 2023 = 80, 2024 = 80 and 2025 = 70. Each agrees with the exam totals printed for that year. Across all papers: **370 marks**, comprising **185 open** (24 questions), **115 closed** (88), and **70 unknown** (12). Later years’ conventions do not establish the 2021 policy.

## 5. Taxonomy and allocation

The BIO taxonomy export has **13 topics**. Of 124 question records, **109** have topic assignments totaling **342.50 marks**. Independently summing the topic-weightage CSV gives **342.50 marks**. The remaining **15** unmatched questions account for **27.50 marks**. Together these reconcile to **370**.

Four taxonomy rows have no textbook chapter: About DNA and RNA, DNA sequencing, Futuristic road ahead, and Introductory concepts. The chapter export assigns **85.17 marks** to its unspecified-chapter bucket (rounded). These marks already have topics. They are separate from the 27.50 marks without a topic. The combined libraries topic points to chapters 5 and 6; the current equal split yields **10.42 marks per chapter** (rounded). The current nine-test suite does not enforce chapter completeness or the allocated-mark invariant. This audit checked the latter directly.

## 6. Saved configuration and secrets

No literal API key or other recognized credential was found in the saved setup or project configuration inspected. The current cloud draft’s complete install script matched the known Python 3.11 environment, hash-locked dependency installation, and pytest commands. Its startup script field is empty. The project file scan covered both saved course YAML configuration files, pytest.ini, requirements.txt, requirements.lock and .gitignore. The scan checked common provider key prefixes, private-key headers and literal assignments to credential-like variable names. The ignore rules cover .env and .env.*. No credential values were retrieved or printed, and no model calls were made.

**Checkpoint:** Both slide files have been inspected. Slide ingestion awaits approval for Step 2.
