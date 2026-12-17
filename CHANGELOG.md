# Changelog

All notable changes to PaperWeave are documented in this file.

## v2.5.0

- **Continuous reflow translation + original artwork floats**: Replaced fixed-page overlay with continuous XeLaTeX reflow translation where figures, tables, and captions are cropped from the original PDF and floated intact.
- **Side-by-side comparison reader**: Added synchronized original-to-translated page navigation via `main.pagemap` with independent right-pane paging.
- **Formula, code, and link protection**: Masked inline math, code spans, and URLs before translation and second-pass review; failed segments shrink batches and fall back explicitly rather than failing silently.
- **Cross-page prose continuation & reference skipping**: Reconnects high-confidence split sentences across page breaks and preserves bibliography sections untranslated.
- **Codebase & hygiene cleanup**: Unified version source (`app/__version__`), removed obsolete fixed-page overlay and figure-text-rewrite code, fixed SQLite connection closing, fixed `\ddagger` allowlist typo, improved Roman page-number detection, added `Retry-After` handling on HTTP 429, and standardized warnings/README output in English.

## v2.4

- Improved typeset LaTeX output: paragraph-break preservation, proportional figure widths, weighted `longtable` column widths, margin page-number omission, and repeated running header/footer removal.
- Switched preview rendering to `pypdfium2` with native single-page original PDF view option.

## v2.1

- Added thinking intensity selection (`Automatic` / `Off` / `Low` / `High` / `Maximum`), configurable max output tokens, and bounded concurrent page reading (default 2).
- Added page/translation checkpointing and automatic low-ink row splitting when vision model output is truncated.
- Batched second-pass translation review and recorded local request duration/token metrics (excluding API keys and chain-of-thought).
- Separated PyInstaller staging directory from installed app directories so upgrades preserve `data/`.

## v2.0

- Single vision-capable `chat/completions` API architecture (removed local OCR/LLM dependencies).
- Bundled English & Simplified Chinese UI with on-demand cached localization for 300+ languages and RTL layout support.
- Project-local SHA-256-verified TinyTeX bootstrap and Windows portable build.
