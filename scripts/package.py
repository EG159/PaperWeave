"""Build a redistributable source ZIP, explicitly excluding credentials and user data."""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = ['README.md', 'CHANGELOG.md', 'SECURITY.md', 'requirements.txt', 'requirements-dev.txt',
         'requirements-build.txt', 'pyproject.toml', '.env.example', '.gitignore', '.gitattributes',
         '.dockerignore', 'Dockerfile', 'compose.yaml', 'run.py', 'desktop.py', 'start.bat', 'start.sh',
         'LICENSE', 'THIRD_PARTY_NOTICES.md', 'runtimes/README.md']


def build():
    destination = ROOT / 'dist' / 'PaperWeave-source.zip'
    destination.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            path = ROOT / name
            if path.exists():
                archive.write(path, 'PaperWeave/' + name)
        for folder in ['app', 'static', 'scripts', 'tests', 'docs','.github']:
            for path in (ROOT / folder).rglob('*'):
                if path.is_file() and '__pycache__' not in path.parts and '.pytest_cache' not in path.parts:
                    archive.write(path, 'PaperWeave/' + path.relative_to(ROOT).as_posix())
    print(destination)
    return destination


if __name__ == '__main__':
    build()
