# Optional portable runtime

The Git repository excludes executable runtimes and download caches.
`python scripts/setup_compiler.py --portable` downloads an official TinyTeX release,
verifies the release SHA-256, installs the required packages, initializes XeLaTeX
and validates its format and fonts. Everything is project-local.

The Windows portable release includes this runtime plus Python and application
dependencies. It needs only a user-supplied vision-model API configuration.
The source launcher installs missing dependencies automatically on first launch.

No OCR weights or local language models are needed.
