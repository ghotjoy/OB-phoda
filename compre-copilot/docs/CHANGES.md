# Slide metadata migration

The BIO F311 slide schema now stores a nullable section_anchor, anchor_page (physical PDF page of its title), and lecture. A pages array retains the physical page number, per-page lecture, text-layer presence, OCR outcome, word count and extracted-text length. This preserves the provenance of both halves of a tiny-slide merge, including merges spanning a lecture boundary. A shared lecture is recorded only when both page labels agree.

The migration rebuilt both uploaded decks through the normal BIO F311 ingestion command in a SQLite transaction. Original source files were read in place. Non-slide records retain their original serialization. The verified SHA-256 digest over all 652 non-slide payloads in document/ordinal order is `741826c4e3ab764931bb61cdb3255ee6eb1df6b3004ffdaf6f1f727aae402b1f`.

## Source roots and retrieval

For each course, the parser reads its configured data directory and optional uploaded material under `.state/<course_id>/uploads/<source folder>/`. BIO F311 and future CS F215 runs share this rule. Duplicate logical document IDs fail ingestion. Git ignores the entire .state directory. The BIO F311 source files therefore need to be available in a restored workspace or supplied again on a fresh checkout.

For Phase 3, source PYQ pages supply citation evidence. PYQ retrieval will use `.state/<course_id>/parsed.sqlite`, table `questions`, which the analytics entry point refreshes transactionally before any provider calls. Each payload contains parsed question text, subparts, and page-relative source spans. The classification plan excludes raw PYQ page chunks.

## Provider settings

Each role under `providers` selects its backend and model independently. The BIO default uses Gemini’s OpenAI-compatible endpoint and reads GEMINI_API_KEY. For a local Ollama server set backend to local, driver to ollama, base_url to its OpenAI-compatible /v1/ endpoint, and model to an installed model name. For an already installed sentence-transformers encoder, use backend local, driver sentence-transformers, and a local model path. The encoder runs with local_files_only enabled. The fake backend is deterministic and used only in test configurations. No dependency or local model was installed during this change.

Run `.venv/bin/python -m compre_copilot.analytics --course bio_f311 --plan-only` for embedding-based planning. The planner compares nonempty inputs to the 14 topic descriptions using cosine similarity. Scores are clipped to [0,1]; they are not calibrated probabilities. It retains the top three candidates and uses an LLM only if the highest score falls below the configured threshold. Empty slides have no label. The plan counts unique uncached classification requests before inference; retries can produce additional HTTP attempts. Running the command without --plan-only consumes the cached embeddings and classifications. Each successful request is committed individually. Changing the embedding provider, endpoint or model selects a separate vector space and cache namespace. Historical untagged cache entries are left intact and unused.

Question, subpart and chunk exports identify the method, model, backend and endpoint of each classification. The review CSV carries the method, model and backend. The topic_marks_by_model CSV breaks down marks by classifier. Where several topics apply, their positive confidence scores proportionally divide the question's marks.
