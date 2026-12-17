# Version 2.5 verification

- Automated test suite passes (`python -m pytest -q`) covering API endpoints, conversion pipeline, continuous reflow translation, original artwork floats, side-by-side comparison mapping (`main.pagemap`), formula/code/URL span protection, rate-limit `Retry-After` handling, i18n bundles, and page splitting/checkpoint recovery.
- Legacy fixed-page overlay (`layout_pdf.py`) and figure-text rewriting (`translate_figures` / `rebuild_figure.py`) from v2.4 were removed after v2.5 standardized on continuous XeLaTeX reflow with cropped original artwork floats and the side-by-side reader.
- CI runs on Ubuntu and Windows across Python 3.11, 3.12, and 3.13 (without XeLaTeX installed; TeX compilation tests execute in local/release environments where XeLaTeX is available).

---

# Version 2.4 verification (historical — superseded by v2.5 reflow)

Date: 2026-11-09 (Asia/Shanghai).

- 65 automated tests pass in the Windows dependency environment used for this repository
  (`python -m pytest -q`). 22 of them are new: 20 layout regressions in `tests/test_layout_overlay.py`
  and 2 pipeline regressions in `tests/test_conversion.py`.
- A synthetic three-page, two-column paper (inline `$...$` mathematics, a four-column table,
  a figure, references, margin page numbers) was run through the full pipeline against a
  simulated API. All 25 translatable segments were placed on the original-layout pages,
  0 were left unplaced and 2 were scaled down; the unsupported paths are covered by tests.
- Line positions were compared between `original.pdf` and `translation.pdf`: title 50.0/47.8 pt,
  left column 214.0/213.2 pt, right column 214.0/211.7 pt, table 707.4/706.9 pt, with matching
  font sizes. A collision check over all rendered pages found no overlapping text or content
  outside the page margins.
- Unit tests pin the fixed behaviours: block-box anchoring for repeated words, placement of a
  heading wider than its source, refusal to guess an ambiguous page-wide match, inline-math
  rendering (`mc²`, `α ≤ β`, `(a)/(b)`), HTML escaping of page content, paragraph breaks,
  weighted table columns, figure width from the original page, margin page-number omission,
  repeated running-header removal, damaged `main.pagemap` tolerance, and a simulated overlay
  failure that keeps the finished translation and still offers `complete.pdf`.
- `translation.pdf` was rendered through the application's own pdfium preview path, not only
  through PyMuPDF.

Known limitations of this version are listed in [OUTPUT-AUDIT.md](OUTPUT-AUDIT.md).

# Version 2.1 verification

Date: 2026-11-04 (Asia/Shanghai).

- 34 automated tests pass in the clean Windows dependency environment.
- Five thinking-intensity selections are checked against outgoing API bodies. Official DeepSeek Automatic/Off disables thinking; Low/High/Maximum enables it with the selected effort.
- Thinking selection, token limit and page concurrency persist without exposing API keys.
- Forced output truncation splits a page into smaller image regions. A simulated interruption resumes the already completed region, without replaying the whole page.
- Concurrent API calls overlap, while final content remains in original page order. MuPDF operations stay serialized.
- Translation and second-pass review are batched. Complete reviewed text is checkpointed; truncated/invalid responses are never treated as completed content.
- The preview endpoint returns a full-page PNG identical to direct rendering of the unchanged PDF. Tests compare pixels and verify the original PDF hash remains unchanged.
- Browser checks confirm the thinking dropdown saves its selected value, and original-page preview supports page controls and zoom.
- The real page 5 that failed in the user's 28-page paper was sent once to the user's existing DeepSeek API using Automatic mode. It returned a complete, schema-valid response in 6.79 seconds: 11 blocks, 3 equation blocks, 1143 output tokens, finish_reason=stop. This is a single-page recovery result, not a whole-document speed or accuracy benchmark. No chain-of-thought or credentials were saved in diagnostics.
- Synthetic end-to-end tests generate and compile original and Chinese PDFs using portable XeLaTeX. Math commands and missing-image placeholders are tested for safe compilation.
- Build staging is separate from installed app directories so rebuilding cannot remove an existing data directory.

Real-model transcription and translation remain subject to review; the recovery test does not establish perfect mathematical or linguistic accuracy. Full multi-platform installation and Docker build were not performed on this Windows machine.

The portable executable was also exercised with host Python/TeX removed from PATH, against a local simulated API. The synthetic conversion, Chinese translation and PDF compilation completed. Batched review used 2 review calls instead of the prior 7 for this fixture. This is a fixture-specific request-count comparison.
