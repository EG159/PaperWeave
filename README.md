# PaperWeave · PDF → LaTeX with your own vision API

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
[![Python 3.11.8+](https://img.shields.io/badge/Python-3.11.8%2B-blue.svg)](https://www.python.org/)

[中文说明](docs/README.zh-CN.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [Verification](docs/VERIFICATION.md)

PaperWeave is a local web app for reconstructing academic PDFs as editable LaTeX projects and translating paper prose into a chosen language. **One user-supplied, image-capable model API handles document understanding, translation and review. No OCR model, local language model, GPU or separate vision server is required.**

![PaperWeave Workbench](docs/workbench.jpg)

## For ordinary Windows users

Download **PaperWeave-Windows-portable.zip** from the project's Releases, extract the entire folder, then open **PaperWeave.exe**. Keep its console open while using the app. Your browser opens at **http://127.0.0.1:8765**.

The portable distribution includes Python, application dependencies, XeLaTeX and the required LaTeX packages and CJK fonts. Do not move the executable out of its folder. In **Settings**, save only:

1. API base URL, normally ending in `/v1`.
2. Your API key.
3. The exact ID of a model that accepts image messages.

Use **Test vision API**, then upload a paper. The test makes a small real API request and may incur your provider's normal usage charge. A successful test validates image-request compatibility, not scientific accuracy. API calls and costs belong to your own account.

The API must implement `POST /chat/completions`, accept `image_url` messages with base64 PNG data, and return text in `choices[0].message.content`. JSON mode is enabled by default; disable it in Settings if the provider does not support `response_format`. This is a specific protocol, not a promise of compatibility with every vendor's native API.

To update a portable installation: close the old app and extract the new release over the same folder. **Keep the existing `data/` directory** to retain API settings, papers, task history and checkpoints.

## Run the source project

Install **Python 3.11.8+** (3.12/3.13 recommended). On Windows, double-click `start.bat`; on macOS/Linux run `bash start.sh`. The launcher creates a private Python environment, installs dependencies, and installs a project-local portable TinyTeX if XeLaTeX is not already available. Initial setup needs internet access and can take several minutes. Later launches reuse installed files.

Configure the model in the webpage. You do not need to edit `.env`. Advanced users may copy `.env.example` to `.env` and set `API_BASE_URL`, `API_KEY`, `API_MODEL` and `UI_LANGUAGE`. Webpage settings take precedence and are saved under `data/preferences.json`.

For VS Code/PyCharm: select `.venv` as the Python interpreter, set the working directory to the project root and run `run.py` after first-time setup. Stop the console with Ctrl+C.

The Windows executable is the no-Python-install route. The source route still needs Python; first-time downloads cannot work without network access. macOS/Linux are source distributions, not Windows executable targets. A `Dockerfile` and `compose.yaml` are also provided (experimental; not CI-tested).

## Languages

- The application detects the **operating system's UI language** (Windows uses the native user UI-language API; other systems use locale settings).
- **Settings → Interface language** can override detection or return to Automatic.
- English and Simplified Chinese interfaces are bundled. Other interfaces are generated through the user's configured model in validated batches, cached locally, and reused across restarts. Before API setup, an unbundled language explicitly falls back to English.
- The same searchable catalogue of **300+ languages**, including script/region variants, is available for interface selection and document translation. Standard BCP-47 codes can also be entered directly.
- Interface language and the target language of a paper are independent. Changing the interface does not alter a paper's translation options.
- Arabic, Hebrew, Persian and other RTL interfaces use right-to-left layout. Translation availability/quality and correct terminology depend on the actual model; interface translations are machine-generated, not professionally certified localization.

Every interface translation must contain all keys and preserve formatting placeholders. Invalid or partial output is rejected before switching the interface. API credentials and paper contents are not part of the interface translation request; only the application's public UI strings are sent.

## Conversion and outputs

The app renders PDF pages as PNGs and asks the vision model to reconstruct all readable content in order. The model returns text, headings, LaTeX math, table cells and normalized figure boxes. The app validates the structure, crops real figures, escapes plain text, restricts math commands, assembles a compilable project and runs XeLaTeX with shell escape disabled. It deliberately does not execute arbitrary LaTeX returned by a model.

Body paragraphs receive a second translation review. Figures, tables and captions retain their original wording and appearance in floating page crops. The Side by side reader shows the original on the left and the complete translation on the right. Turning the original page locates its translation. The right pane can also turn pages independently.

```text
original.pdf
source/main.tex, main.pdf, assets/, pages/, compile.log
translated/main.tex, main.pdf, assets/, compile.log
translation.pdf, complete-translation.pdf
document.json, translated-document.json
report.json, labels.json, README.md
```

PDFs exist only when their compilation succeeds. A failed translation or build produces an explicit partial result, with the available original project and diagnostic records. The original PDF is unchanged. Missing image coordinates produce safe placeholders; add the referenced image under `assets/` to replace one.

Upload the contents of `source` or `translated` as an Overleaf project and choose **XeLaTeX**. Locally, run `xelatex -no-shell-escape main.tex` twice from that directory. `report.json` contains source/target text, review concerns and build status. The artwork entries record the original page, crop coordinates and any whole-page fallback.

## Accuracy and privacy

No model can guarantee perfect transcription or translation of arbitrary papers. This is semantic reconstruction, not recovery of the author's original TeX or a pixel-identical journal template. Check formulas, references, tables, negation, numbers, scientific claims and low-resource languages. The translated PDF flows continuously and keeps the original artwork. A second model pass is not an independent human expert review.

Paper pages, text and figure regions are sent to the configured model provider. Local storage does not make remote API processing private or offline. Files, credentials and UI caches stay under the local `data/` directory; generated distribution packages exclude them. Only bind the app to localhost. It is a single-user, single-process application, not a public hosting service. See [SECURITY.md](SECURITY.md) for details.

## Build and publish on GitHub

```powershell
python -m pip install -r requirements-dev.txt -r requirements-build.txt
python -m pytest -q
python scripts/package.py
python scripts/setup_compiler.py --portable
python scripts/build_windows.py
```

- `dist/PaperWeave-source.zip`: clean source package; includes the automatic dependency bootstrap, but not executable runtimes or user data.
- `dist/PaperWeave-Windows-portable.zip`: executable, Python dependencies and validated portable XeLaTeX. Publish this as a **Release asset**, not as a tracked Git file.
- A `.sha256` file accompanies the portable ZIP.
- Commit source, tests, documentation and workflow files. `.gitignore` excludes runtime/download directories, build environments, secrets and papers.
- Preserve all third-party license files in executable releases. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Portable TinyTeX is downloaded from [the official releases](https://github.com/rstudio/tinytex-releases) and checked against the release SHA-256 before extraction/execution. Setup installs fonts/packages and validates the XeLaTeX format. On Windows, non-ASCII project directories get a project-specific ASCII directory junction under local application data so TeX's path discovery works; it contains no paper data or credentials. No global PATH or TeX installation is changed.

The repository includes a cross-platform CI test workflow (Python 3.11–3.13 on Linux and Windows; CI does not install XeLaTeX, so TeX compilation assertions run in environments with XeLaTeX installed). Model protocol and pipeline tests use explicit fixtures; they do not spend real API credits or certify a model's document accuracy. Windows portable runtime and executable are separately smoke-tested when producing a release.

See [CHANGELOG.md](CHANGELOG.md) for release history and [docs/VERIFICATION.md](docs/VERIFICATION.md) for verification details.
