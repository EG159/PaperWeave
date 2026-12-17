# Security Policy

## Scope and Trust Model

PaperWeave is a **single-user, local-only** desktop/web application:

- The server only binds to loopback (`127.0.0.1`, `localhost`, or `::1`) and enforces `TrustedHostMiddleware` plus `Origin` checks on state-changing requests. Do not expose it to a public network or shared host.
- **Untrusted model outputs**: Document content and vision-model responses are treated as untrusted data. Plain text is LaTeX-escaped, math commands/environments are restricted to an explicit allowlist, and XeLaTeX always runs with `-no-shell-escape`.
- **Portable TeX verification**: `scripts/setup_compiler.py` downloads TinyTeX from official GitHub releases and verifies the SHA-256 digest before extraction or execution.

## API Key Storage and Privacy

- Your API key is stored locally in `data/preferences.json` (or `.env` if configured manually) and is never returned by the HTTP API or included in exported source/portable packages.
- On POSIX systems, `data/preferences.json` is written with `0600` permissions. On Windows, the file is stored in plaintext inside the local `data/` directory without OS-level credential encryption — treat your local `data/` directory as private and never commit it to Git.
- Paper pages, extracted text, and figure crops are sent to your configured third-party model API. Local storage does not make remote API inference offline or private.

## Reporting a Vulnerability

Please open a private security advisory on GitHub (or contact the repository maintainer directly) rather than filing a public issue with exploit details.
