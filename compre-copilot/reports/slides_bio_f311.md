# BIO F311 slide ingestion checkpoint

The rebuilt BIO store contains 1,499 chunks. All 873 physical slide pages are cited exactly once. The page count includes slides with no machine-readable text.

## Per-document coverage

| Source PDF | Type | Physical pages cited / total | Chunks | Exceptions |
|---|---|---:|---:|---|
| Revised BIO F311 Rec. DNA tech 01.08.26.pdf | handout | 2 / 2 | 2 | — |
| Compre_Part_A_Answer_key-2023.pdf | pyq | 5 / 5 | 5 | — |
| Compre_Part_B_Answer_key.docx-2023.pdf | pyq | 3 / 3 | 3 | — |
| Compre_final_question_paper24.pdf | pyq | 6 / 6 | 6 | — |
| Compre_question_paper25.pdf | pyq | 2 / 2 | 2 | — |
| Compree_final_rDNA_PART_A_closed_book_wo_Ak.docx-2022.pdf | pyq | 12 / 12 | 12 | — |
| _Compre A-2021.pdf | pyq | 2 / 2 | 2 | — |
| _Compre B-2021.pdf | pyq | 2 / 2 | 2 | — |
| compree_Openbook_rDNA_setA_-2022.pdf | pyq | 9 / 9 | 9 | — |
| rec_postmids_260820_003620.pdf | slide | 400 / 400 | 398 | Citation only after OCR on p. 381 |
| rec_premids_260820_003558.pdf | slide | 473 / 473 | 449 | — |
| RDNAT TB Gene_Cloning_and_Manipulation_Second_Edition.pdf | textbook | 272 / 275 | 609 | Blank pages 5, 7, 9 |

## Slide chunks by lecture

| Deck | Lecture label | Chunks |
|---|---|---:|
| rec_postmids_260820_003620.pdf | Lecture unconfirmed | 369 |
| rec_postmids_260820_003620.pdf | Lecture 22 | 29 |
| rec_premids_260820_003558.pdf | Lecture 2 | 21 |
| rec_premids_260820_003558.pdf | Lecture 3 | 23 |
| rec_premids_260820_003558.pdf | Lecture unconfirmed | 207 |
| rec_premids_260820_003558.pdf | Lecture 4 | 28 |
| rec_premids_260820_003558.pdf | Lecture 5 | 35 |
| rec_premids_260820_003558.pdf | Lecture 6 | 38 |
| rec_premids_260820_003558.pdf | Lecture 7 | 23 |
| rec_premids_260820_003558.pdf | Lecture 8 | 37 |
| rec_premids_260820_003558.pdf | Lectures 11 and 12 | 37 |

Lecture ranges follow numbered titles and visible section boundaries. Pre-midterm lectures 11 and 12 share a title on pp. 278 and 304. They are counted together. Post-midterm pp. 26–56 are assigned to lecture 22. Page 57 precedes a new title on p. 58 and its lecture number is unconfirmed. Unconfirmed pages retain individual citations. Within a confirmed range, an adjacent slide can join a slide under 12 words when both share the same printed label. Local OCR supplied text where available; diagram and OCR accuracy have not been manually graded.

## Sample stored excerpts

| Deck | Physical page range | Lecture | Excerpt |
|---|---|---|---|
| rec_postmids_260820_003620.pdf | 1–1 | Lecture unconfirmed | MAKING DNA LIBRARIES Chapter 5 (TB)… |
| rec_premids_260820_003558.pdf | 1–1 | Lecture 2 | BIO F311 Recombinant DNA Technology Lecture 2 Prof. Vidya Ra… |
| rec_premids_260820_003558.pdf | 23–24 | Lecture 3 | Lecture 3: Our Journey with DNA….. Begins today………………. Histo… |

## Checks and printing

Reparsing the eight exam PDFs from the rebuilt store produced 124 questions. Marks reconcile by year: 2021 (70), 2022 (70), 2023 (80), 2024 (80), 2025 (70), totaling 370. The SHA-256 digest of all 652 non-slide payloads matched the baseline. All stored chunk text hashes verified.

The uploaded PDFs are available under the configured project-local source root `.state/bio_f311/uploads/`. Resolve slide document IDs relative to that directory. All physical page numbers are one-based. No reliable printed labels were extracted for these two decks. The config leaves `slides_per_printed_page`, `slide_offset`, and `sheet_offset` null pending the actual print layout.
