# Crible

> Local tool (Docker, 127.0.0.1, no outbound network) for reading and triaging a document corpus: prioritisation by a lexical **attention index**, filters by type, category, topic and country, a graph of correspondence and co-citations, a timeline, and full-text search — every signal is traced back to the snippet that justifies it.

Local reading aid for the "usaid-files" set (242 PDFs, 3 spreadsheets, 3 webinar videos). Everything runs in Docker, needs no outbound network, and the page is served only on `127.0.0.1`.

## Usage

```bash
make build      # image (poppler, tesseract, FastAPI)
make test       # 17 tests
make ingest     # PDF/XLSX -> text (OCR for scans) -> SQLite in ./db
make themes     # recompute topic tags on an existing DB (no OCR)
make up         # http://127.0.0.1:8000
```

`DATA_DIR` (default `/home/hychion/USAIDLEAK/extracted`): folder of the extracted files. It is mounted **read-only**. The web container runs `read_only`, `cap_drop: ALL`, under your UID.

## What the interface shows

| Tab | Content |
|---|---|
| Documents | list ranked by attention index; filters by type / category / **topic** / country; a record showing **the snippets that justify the index**, the countries and organisations cited, and the correspondents |
| Graph | 3 layers: *people* (who writes to whom, from email headers), *co-cited organisations*, *organisations ↔ countries*. Clicking a node filters the documents |
| Timeline | documents per month, including those with an index ≥ 8 |
| Search | full text (SQLite FTS5) with snippets |

## Method and limits (read before interpreting)

- **The attention index is not a verdict.** It is a count of lexical patterns (`src/usaidviz/lexicon.py`) weighted by category: content moderation, platform coordination, political process, discretion/litigation, funding, security apparatus. It decides *what to read first*. Every point is traced back to a sentence.
- **Topics are a separate axis.** Topic tags (e.g. *Health/Covid*, *Opposition funding / "revolution"*) only drive the topic filter; they do **not** affect the attention index — talking about a topic is not the same as being sensitive. Edit a topic in `lexicon.py`, then re-run `make themes` (no OCR needed).
- The lexicon is editable: any hypothesis can be tested by changing a pattern and re-running `make ingest` / `make themes`. A good habit: look for what **contradicts** your starting hypothesis.
- A document that is "sensitive" per the lexicon may be mundane (a lawyer advising against a press release is not, in itself, proof of concealment). Read the source ("open original" button) before any conclusion.
- **OCR**: pages with no text layer are read by Tesseract (English). They are marked `[OCR]`; recognition errors are possible.
- **Countries**: exact-name detection; ambiguous names (Georgia, Jordan, Chad…) are deliberately excluded to avoid false positives.
- **People**: extracted from email headers. Redacted addresses are identified as `name@domain`. These are names of civil servants and partners: do not republish them as-is outside an analytical context.
- **Videos (.mp4)**: not processed. Transcription is possible with faster-whisper, then adding them as documents (not done).

## Security

- The archive and extracted files are treated as untrusted data: `:ro` mount, no code executed from them, `python -P` for ingestion, subprocesses called with the path as an argument.
- Search input is escaped for FTS5, the category and topic are validated against an allow-list, and file access is limited to `DATA_DIR` (path-traversal guard).
- D3 is vendored (`static/vendor/d3.min.js`, v7.9.0, sha256 `f2094bbf6141b359722c4fe454eb6c4b0f0e42cc10cc7af921fc158fceb86539`): no CDN.

## License

Apache License 2.0 — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). The license covers **this software only**, not any document corpus processed with it.
