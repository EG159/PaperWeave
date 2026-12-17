"""One-click dependency setup using Python's standard library."""
import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def prepare():
    if sys.version_info < (3,11,8):
        raise SystemExit('Install Python 3.11.8+ (recommended 3.12/3.13), then run this launcher again.')
    environment=ROOT/'.venv'
    python=environment/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not python.exists():
        print('Creating a project-local Python environment…',flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
    requirements=ROOT/'requirements.txt'
    stamp=environment/'paperweave-requirements.sha256'
    digest=hashlib.sha256(requirements.read_bytes()).hexdigest()
    if not stamp.exists() or stamp.read_text()!=digest:
        subprocess.run([str(python),'-m','pip','install','-r',str(requirements)],check=True)
        stamp.write_text(digest)
    subprocess.run([str(python),str(ROOT/'scripts/setup_compiler.py')],cwd=ROOT,check=True)
    return python


if __name__=='__main__':
    interpreter=prepare()
    subprocess.run([str(interpreter),str(ROOT/'run.py')],cwd=ROOT,check=True)
